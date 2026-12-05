"""Bounded anonymous/API-key HTTPS. Never reads browser profiles or cookies."""
import http.client
import json
import os
import re
import shutil
import ssl
import urllib.error
import urllib.parse
import urllib.request
import time
from .common import Rejected,integer,text
from .storage import MAX_FILE,MIN_FREE,preflight

GOOGLE_HOSTS={"www.googleapis.com","drive.google.com","drive.usercontent.google.com","docs.google.com"}
SCHOOL_HOSTS={"didattica.polito.it","file.didattica.polito.it"}
CUT_OFF={"network_unavailable","incomplete_download","download_size_mismatch"}   # transfers that stopped short (D69)
# A connection dropped while sending or reading is not wrapped by urllib (review 2026-12-05: RemoteDisconnected
# escaped and failed a whole Drive check, or became a storage error that is never retried).
DROPPED=(TimeoutError,ConnectionError,http.client.HTTPException,ssl.SSLError)
# An allowed host may hand downloads to servers with changing names. Only these exact shapes are accepted:
# docs.google.com sends Docs/Sheets/Slides exports to e.g. doc-08-cc-docstext.googleusercontent.com (seen 2026-10-20).
HOST_PATTERNS={"docs.google.com":re.compile(r"doc-[0-9a-z]{2}-[0-9a-z]{2}-(docstext|sheets|slides)\.googleusercontent\.com")}


def allowed_url(url,hosts):
    p=urllib.parse.urlsplit(url)
    host=p.hostname or ""
    known=host in hosts or any(pattern.fullmatch(host) for parent,pattern in HOST_PATTERNS.items() if parent in hosts)
    if p.scheme!="https" or not known or p.username or p.password or p.port not in (None,443):raise Rejected("unapproved_remote_destination")
    return url


class Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self,hosts):self.hosts=hosts
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        allowed_url(newurl,self.hosts)
        return super().redirect_request(req,fp,code,msg,headers,newurl)


class Transport:
    def __init__(self,hosts,opener=None):
        self.hosts=set(hosts)
        self.opener=opener or urllib.request.build_opener(Redirects(self.hosts))

    def open(self,url,method="GET",headers=None):
        allowed_url(url,self.hosts)
        request=urllib.request.Request(url,method=method,headers={"User-Agent":"CourseSync/0.2 local-personal-study",**(headers or {})})
        try:return self.opener.open(request,timeout=60)
        except urllib.error.HTTPError as error:raise Rejected("http_"+str(error.code)) from None
        except (urllib.error.URLError,OSError,http.client.HTTPException):raise Rejected("network_unavailable") from None

    def body(self,url,maximum=16*1024**2,headers=None):
        with self.open(url,headers=headers) as response:
            declared=response.headers.get("Content-Length")
            if declared and int(declared)>maximum:raise Rejected("response_size_limit")
            try:data=response.read(maximum+1)
            except DROPPED:raise Rejected("network_unavailable") from None
            if len(data)>maximum:raise Rejected("response_size_limit")
            return data

    def head(self,url,clock):
        try:
            with self.open(url,method="HEAD") as response:
                length=response.headers.get("Content-Length")
                return {"status":response.status,"content_length":int(length) if length is not None else None,"last_modified":response.headers.get("Last-Modified"),"observed_at":clock()}
        except Rejected as error:
            if error.code.startswith("http_"):
                return {"status":int(error.code[5:]),"content_length":None,"last_modified":None,"observed_at":clock()}
            raise

    def download(self,url,destination,expected_size=None,headers=None):
        if expected_size is not None:integer(expected_size)
        destination.parent.mkdir(parents=True,exist_ok=True)
        if destination.exists():raise Rejected("download_target_exists")
        free=shutil.disk_usage(destination.parent).free
        if expected_size is not None:preflight(expected_size,free)
        elif free<MIN_FREE:raise Rejected("disk_limit")
        partial=destination.with_suffix(destination.suffix+".part")
        if partial.exists():raise Rejected("partial_candidate_requires_review")
        count=0;started=time.monotonic();created=False
        try:
            with self.open(url,headers=headers) as response:
                content_length=response.headers.get("Content-Length")
                if content_length:
                    declared=int(content_length);preflight(declared,free)
                    if expected_size is not None and declared!=expected_size:raise Rejected("remote_size_changed")
                with partial.open("xb") as output:
                    created=True
                    try:
                        while True:
                            if time.monotonic()-started>=15*60:raise Rejected("download_budget_review_required")
                            block=response.read(min(1024**2,MAX_FILE-count+1))
                            if not block:break
                            if count+len(block)>MAX_FILE:raise Rejected("file_limit")
                            if shutil.disk_usage(destination.parent).free-2*len(block)<MIN_FREE+count:raise Rejected("disk_limit")
                            output.write(block);count+=len(block)
                    except DROPPED:
                        raise Rejected("network_unavailable") from None   # cut off mid-transfer: temporary (D69)
                    output.flush();os.fsync(output.fileno())
            if expected_size is not None and count!=expected_size:raise Rejected("download_size_mismatch")
            if content_length and count!=int(content_length):raise Rejected("incomplete_download")
        except Rejected as error:
            # D69: the next check may try again in a new attempt folder; this attempt's own cut-off bytes can never be
            # verified, so they are not kept. A .part left by a crash (found above) is still left for review.
            if created and error.code in CUT_OFF:partial.unlink(missing_ok=True)
            raise
        partial.rename(destination)
        return {"path":str(destination),"size":count}


class DriveAPI:
    def __init__(self,key,transport=None):
        self.key=text(key)
        self.transport=transport or Transport(GOOGLE_HOSTS)

    def list_folder(self,folder_id,page_token=None):
        if any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in text(folder_id)):raise Rejected("invalid_drive_id")
        params={"q":"'"+folder_id+"' in parents and trashed = false","pageSize":"1000","fields":"nextPageToken,incompleteSearch,files(id,name,mimeType,size,md5Checksum,modifiedTime,version,parents,shortcutDetails)","key":self.key}
        if page_token:params["pageToken"]=page_token
        data=self.transport.body("https://www.googleapis.com/drive/v3/files?"+urllib.parse.urlencode(params))
        try:payload=json.loads(data)
        except (ValueError,UnicodeError):raise Rejected("invalid_drive_json") from None
        if not isinstance(payload,dict) or not isinstance(payload.get("files"),list):raise Rejected("invalid_drive_listing")
        return payload

    def download_url(self,file_id):
        return "https://www.googleapis.com/drive/v3/files/"+urllib.parse.quote(text(file_id),safe="")+"?"+urllib.parse.urlencode({"alt":"media","key":self.key})

"""Deterministic adapters for observed school DOM and public Drive listings.

School data comes from the dedicated program Chrome context. These functions
parse data only; page text cannot run commands or access authentication files.
"""
import json
import re
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit, parse_qs, urlencode
from .common import Rejected, text, encoded, sha, blocked_rules, HOLD_BATCH, SUBMISSION_FOLDER, GROUP_WORK_FILE, GROUP_WORK_FILES
from .transport import Transport, GOOGLE_HOSTS, allowed_url, SCHOOL_HOSTS

VERSION = "coursesync-dom-public-1"
ID = re.compile(r"^[A-Za-z0-9_-]+$")


def batch(container, parent, observed, entries, terminal, cursor="", next_cursor=None, revision=0):
    return dict(container_id=container, parent_id=parent, cursor=cursor,
                next_cursor=next_cursor, observed_at=observed,
                terminal_evidence=terminal, entries=entries, revision=revision)


def entry(remote, name, kind, parent, **metadata):
    return dict(remote_id=text(remote), name=text(name), kind=kind,
                parent_id=parent, metadata=metadata)


def school_identity(settings, observed):
    heading=text(observed.get("heading"))
    options=observed.get("selected")
    if not isinstance(options,list) or len(options)!=1:raise Rejected("school_selection_ambiguous")
    option=options[0]; selected=text(option.get("text"))
    params=parse_qs(urlsplit(text(option.get("value"))).query)
    code=settings["course_code"]; assignment=settings["teaching_assignment_id"]
    if code not in heading or code not in selected or settings["academic_year"] not in selected or params.get("to_inc")!=[str(assignment)] or params.get("cod_ins")!=[code]:
        raise Rejected("source_identity_mismatch")
    return {"course_code":code,"academic_year":settings["academic_year"],
            "teaching_assignment_id":assignment,"evidence":encoded(observed).decode()}


def school_listing(raw, container, parent, observed, heads=None):
    try:rows=json.loads(raw)
    except (ValueError,UnicodeError):raise Rejected("school_json_or_login_invalid") from None
    if not isinstance(rows,list):raise Rejected("invalid_school_listing")
    entries=[]; downloads={}; heads=heads or {}
    for row in rows:
        required={"isDirectory","name","key","parent","created","size","url","contentType"}
        if not isinstance(row,dict) or not required<=set(row) or type(row["isDirectory"]) is not bool:raise Rejected("invalid_school_entry")
        remote=text(row["key"])
        if not remote.isdecimal():raise Rejected("invalid_school_id")
        if container!="material:root" and row["parent"]!=container:raise Rejected("school_parent_mismatch")
        metadata={"created":row["created"],"size":row["size"],"mime_type":row["contentType"]}
        if not row["isDirectory"]:
            url=allowed_url(text(row["url"]),SCHOOL_HOSTS)
            if urlsplit(url).path!="/dl/MATDID/"+remote:raise Rejected("school_file_id_mismatch")
            downloads[remote]=url
            if remote in heads:metadata["head"]=heads[remote]
        entries.append(entry(remote,row["name"],"folder" if row["isDirectory"] else "file",container,**metadata))
    return batch(container,parent,observed,entries,"Complete authenticated school JSON array parsed; "+sha(raw.encode("utf-8"))),downloads


def school_news(rows, observed):
    if not isinstance(rows,list):raise Rejected("invalid_school_news")
    entries=[]
    for row in rows:
        remote=text(row.get("id")); body=" ".join(text(row.get("text")).split())
        if not remote.isdecimal():raise Rejected("announcement_id_required")
        published=re.search(r"\[\s*(\d{2}/\d{2}/\d{4})\s*\]",body)
        entries.append(entry("news:"+remote,"Announcement "+remote,"announcement","news:root",
                             body=body,published_raw=published.group(1) if published else None))
    return batch("news:root",None,observed,entries,"Complete rendered news table captured by fixed DOM extractor")


class PublicDriveHTML(HTMLParser):
    """Parse the observed embeddedfolderview, retaining IDs and shortcut targets."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows=[]; self.stack=[]; self.current=None; self.title_depth=None
        self.saw_entries=False; self.closed_entries=False; self.entries_depth=None; self.pagination=False

    def handle_starttag(self,tag,attrs):
        a=dict(attrs); classes=a.get("class","").split()
        if tag in ("meta","link","img","input","br","hr","source","wbr","area","base","embed","param","track"):return
        self.stack.append(tag); depth=len(self.stack)
        if "flip-entries" in classes:self.saw_entries=True;self.entries_depth=depth
        if "flip-entry" in classes:
            remote=a.get("id","").removeprefix("entry-")
            if not ID.fullmatch(remote):raise Rejected("invalid_drive_id")
            self.current={"id":remote,"name":"","href":None,"folder":False,"shortcut":False,"depth":depth}
        if a.get("rel")=="next" or "nextPageToken" in a.get("href","") or "load-more" in classes:self.pagination=True
        if self.current:
            if tag=="a" and a.get("href"):self.current["href"]=a["href"]
            if a.get("aria-label")=="Folder":self.current["folder"]=True
            if "drive-shortcut-icon" in classes:self.current["shortcut"]=True
            if "flip-entry-title" in classes:self.title_depth=depth

    def handle_endtag(self,tag):
        if not self.stack or tag not in self.stack:return
        # HTML void elements are deliberately absent from the stack.
        depth=len(self.stack)
        if self.current and depth==self.current["depth"]:
            self.rows.append(self.current);self.current=None
        if self.title_depth==depth:self.title_depth=None
        if self.entries_depth==depth:self.closed_entries=True
        while self.stack:
            popped=self.stack.pop()
            if popped==tag:break

    def handle_data(self,data):
        if self.current and self.title_depth:self.current["name"]+=data


# Google Docs/Sheets/Slides have no file to download; they are exported. One format per type, chosen
# because repeated exports give identical bytes (tested 2026-10-20; Slides as .pptx did not).
EXPORT_FORMATS={"document":"pdf","presentation":"pdf","spreadsheets":"xlsx"}


def export_url(kind, file_id):
    return "https://docs.google.com/"+kind+"/d/"+file_id+"/export?"+urlencode({"format":EXPORT_FORMATS[kind]})


def public_drive_listing(raw, folder, parent, observed):
    parser=PublicDriveHTML()
    try:parser.feed(raw.decode("utf-8"));parser.close()
    except (UnicodeError,ValueError):raise Rejected("invalid_public_drive_html") from None
    if not parser.saw_entries or not parser.closed_entries:raise Rejected("public_drive_listing_unrecognized")
    entries=[];downloads={}
    for row in parser.rows:
        url=allowed_url(text(row["href"]),GOOGLE_HOSTS);path=urlsplit(url).path
        match=re.fullmatch(r"/drive/folders/([A-Za-z0-9_-]+)",path)
        if match:
            target=match.group(1)
            if row["shortcut"] or target!=row["id"]:
                entries.append(entry(row["id"],row["name"],"shortcut",folder,target_id=target,target_kind="folder"))
            else:entries.append(entry(row["id"],row["name"],"folder",folder))
        else:
            match=re.fullmatch(r"/file/d/([A-Za-z0-9_-]+)/(?:view|preview)",path)
            native=re.fullmatch(r"/(spreadsheets|document|presentation)/d/([A-Za-z0-9_-]+)/(?:edit|view|preview)",path)
            if native and native.group(2)==row["id"]:
                mime={"spreadsheets":"spreadsheet","document":"document","presentation":"presentation"}[native.group(1)]
                entries.append(entry(row["id"],row["name"],"file",folder,mime_type="application/vnd.google-apps."+mime))
                downloads[row["id"]]=export_url(native.group(1),row["id"])
            elif match and match.group(1)==row["id"]:
                entries.append(entry(row["id"],row["name"],"file",folder))
                downloads[row["id"]]="https://drive.google.com/uc?"+urlencode({"export":"download","id":row["id"]})
            else:raise Rejected("unsupported_drive_entry")
    terminal=None if parser.pagination else "Recognized closed server-rendered flip-entries; no pagination control; "+sha(raw)
    return batch(folder,parent,observed,entries,terminal),downloads


def blocked_root_folders(entries, excluded, gaps, rules, resolved=()):
    """Add the blocked root folders (`rules`, from blocked_rules) to `excluded`. Returns True when the scan must stop.
    `resolved`: names whose folder ID an earlier check recorded; that ID is excluded already, so the folder may be
    renamed or gone without stopping the scan (review 2026-12-05; the ledger's check does the same)."""
    stop=False
    for name,required in rules.items():
        matches=[e["remote_id"] for e in entries if e["kind"]=="folder" and e["name"]==name]
        if len(matches)>1 or (required and len(matches)!=1 and not (not matches and name in resolved)):
            gaps.append({"code":"excluded_subtree_ambiguous","reference":name});stop=True
        excluded.update(matches)
    return stop


def hold_new(entries, folder, at_root, known, trusted, excluded, held, gaps, checked=()):
    """New top-level folders are listed but not opened; a folder gaining HOLD_BATCH+ new files has them held (R8, R9).
    D64: a new folder at any depth whose name looks like a hand-in place is held too, and a folder gaining
    GROUP_WORK_FILES+ new files named like group work ("Group05.pdf") has them held even in a small batch.
    `checked`: approved folders that still get the batch checks (Claude approved them from their name alone, review
    2026-12-05); only the user's own `collect` turns them off."""
    for e in entries:
        if e["kind"]=="folder" and e["remote_id"] not in known and e["remote_id"] not in excluded and e["remote_id"] not in trusted \
                and (at_root or SUBMISSION_FOLDER.search(e["name"])):
            held.add(e["remote_id"]);gaps.append({"code":"folder_held","reference":e["remote_id"]})
    new_files=[e for e in entries if e["kind"]=="file" and e["remote_id"] not in known]
    if (folder not in trusted or folder in checked) and (len(new_files)>=HOLD_BATCH or sum(1 for e in new_files if GROUP_WORK_FILE.search(e["name"]))>=GROUP_WORK_FILES):
        gaps.append({"code":"files_held","reference":folder})


def collect_public_drive(settings, clock, save_raw, transport=None, limit=50,deadline=None,excluded_ids=(),known_ids=None,trusted_ids=(),resolved_names=(),checked_ids=()):
    """Guarded caller supplies clock and immutable raw capture sink. Never enters deliveries."""
    transport=transport or Transport(GOOGLE_HOSTS)
    root=settings["folder_id"];rules=blocked_rules(settings);pending=[(root,None)];visited=set();batches=[];downloads={};gaps=[]
    excluded=set(excluded_ids);held=set();trusted=set(trusted_ids)
    while pending and len(batches)<limit:
        if deadline and datetime.fromisoformat(clock().replace('Z','+00:00'))>=deadline:break
        folder,parent=pending.pop(0)
        if folder in visited or folder in excluded:continue
        visited.add(folder)
        try:
            raw=transport.body("https://drive.google.com/embeddedfolderview?"+urlencode({"id":folder}))
            observed=clock();save_raw(folder,raw)
            b,links=public_drive_listing(raw,folder,parent,observed)
        except Rejected as error:
            gaps.append({"code":error.code,"reference":folder});continue
        batches.append(b);downloads.update(links)
        if folder==root:
            ambiguous=blocked_root_folders(b["entries"],excluded,gaps,rules,resolved_names)
            if ambiguous:break
        if known_ids is not None:hold_new(b["entries"],folder,folder==root,known_ids,trusted,excluded,held,gaps,checked_ids)
        for e in b["entries"]:
            if e["kind"]=="folder" and e["remote_id"] not in excluded and e["remote_id"] not in held:pending.append((e["remote_id"],folder))
    gaps.extend({"code":"batch_limit","reference":p[0]} for p in pending)
    return {"collector_version":VERSION,"identity":{"folder_id":root,"evidence":"Public HTTPS embedded listing for configured root; raw HTML retained"},"batches":batches,"gaps":gaps},downloads


def make_manifest(collection, check, attempt):
    return {**collection,"check_id":check["check_id"],"source_id":check["source_id"],
            "configuration_revision":check["configuration_revision"],"collection_attempt_id":attempt["collection_attempt_id"]}


def collect_drive_api(settings, api, clock, save_raw, limit=50,deadline=None,excluded_ids=(),known_ids=None,trusted_ids=(),resolved_names=(),checked_ids=()):
    """API pagination with exact source fields; caller owns guard and API key."""
    root=settings["folder_id"];rules=blocked_rules(settings);pending=[(root,None)];visited=set();batches=[];downloads={};gaps=[];excluded=set(excluded_ids);held=set();trusted=set(trusted_ids)
    while pending and len(batches)<limit:
        if deadline and datetime.fromisoformat(clock().replace('Z','+00:00'))>=deadline:break
        folder,parent=pending.pop(0)
        if folder in visited or folder in excluded:continue
        visited.add(folder);cursor="";tokens=set();folder_entries=[];closed=False
        while len(batches)<limit:
            if deadline and datetime.fromisoformat(clock().replace('Z','+00:00'))>=deadline:break
            if cursor in tokens:
                gaps.append({"code":"cursor_cycle","reference":folder});break
            tokens.add(cursor)
            try:payload=api.list_folder(folder,cursor or None)
            except Rejected as error:
                gaps.append({"code":error.code,"reference":folder});break
            save_raw(folder,encoded(payload));observed=clock();entries=[]
            for row in payload["files"]:
                remote=text(row.get("id"));name=text(row.get("name"));mime=text(row.get("mimeType"))
                if not ID.fullmatch(remote) or folder not in row.get("parents",[]):raise Rejected("drive_parent_or_id_mismatch")
                kind="folder" if mime=="application/vnd.google-apps.folder" else "shortcut" if mime=="application/vnd.google-apps.shortcut" else "file"
                metadata={"mime_type":mime}
                for remote_key,local_key in (("md5Checksum","md5"),("modifiedTime","modified_time"),("version","source_revision")):
                    if remote_key in row:metadata[local_key]=row[remote_key]
                if "size" in row:
                    value=row["size"]
                    if not isinstance(value,str) or not value.isdecimal():raise Rejected("invalid_drive_size")
                    metadata["size"]=int(value)
                if kind=="shortcut":
                    target=row.get("shortcutDetails",{});metadata.update(target_id=text(target.get("targetId")),target_kind=target.get("targetMimeType"))
                e=entry(remote,name,kind,folder,**metadata);entries.append(e);folder_entries.append(e)
                if kind=="file" and not mime.startswith("application/vnd.google-apps."):downloads[remote]=True
            next_cursor=payload.get("nextPageToken")
            if next_cursor is not None:text(next_cursor)
            if payload.get("incompleteSearch"):gaps.append({"code":"drive_incomplete_search","reference":folder})
            batches.append(batch(folder,parent,observed,entries,"API nextPageToken absent" if next_cursor is None else None,cursor,next_cursor))
            if next_cursor is None:closed=True;break
            cursor=next_cursor
        if folder==root:
            if not closed:
                gaps.append({"code":"excluded_subtree_ambiguous","reference":next(iter(rules),root)});break
            if blocked_root_folders(folder_entries,excluded,gaps,rules,resolved_names):break
        if known_ids is not None and closed:hold_new(folder_entries,folder,folder==root,known_ids,trusted,excluded,held,gaps,checked_ids)
        for e in folder_entries:
            if e["kind"]=="folder" and e["remote_id"] not in excluded and e["remote_id"] not in held:pending.append((e["remote_id"],folder))
        if not closed:gaps.append({"code":"batch_limit","reference":folder})
    gaps.extend({"code":"batch_limit","reference":p[0]} for p in pending)
    return {"collector_version":"coursesync-drive-api-1","identity":{"folder_id":root,"evidence":"API parent-scoped enumeration; response fields retained without request key"},"batches":batches,"gaps":gaps},downloads

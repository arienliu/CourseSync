"""Lifetime-held OS mutex, private inherited pipes, and conservative recovery."""
import base64
import ctypes
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from .common import Rejected, encoded, parse, uid, now, sha, text
from .ledger import Ledger
from .service import Service


def process_birth(pid):
    if os.name != "nt":
        from .system import unix_process_birth
        return unix_process_birth(pid)   # Linux /proc; macOS `ps` (M12, untested on a Mac)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.GetProcessTimes.argtypes = [ctypes.c_void_p, *([ctypes.POINTER(ctypes.c_uint64)] * 4)]
    kernel.GetProcessTimes.restype = ctypes.c_int
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.WaitForSingleObject.restype = ctypes.c_uint32
    handle = kernel.OpenProcess(0x1000 | 0x100000, False, pid)
    if not handle:
        error = ctypes.get_last_error()
        if error == 87: return None
        # Access denied: a protected or SYSTEM process reuses the number. CourseSync's own guard and coordinator run
        # as this user and can always be opened, so this is never one of them (review 2026-12-05: after a crash
        # this blocked every start until the other process ended).
        if error == 5 and pid != os.getpid(): return "inaccessible:" + str(pid)
        raise Rejected("process_identity_unobservable")
    times = [ctypes.c_uint64() for _ in range(4)]
    try:
        state = kernel.WaitForSingleObject(handle, 0)
        if state == 0:
            return None  # Terminated process objects can remain queryable on Windows.
        if state != 0x102:
            raise Rejected("process_identity_unobservable")
        if not kernel.GetProcessTimes(handle, *[ctypes.byref(x) for x in times]):
            raise Rejected("process_identity_unobservable")
        return str(times[0].value)
    finally:
        kernel.CloseHandle(handle)


def same_process(pid, birth):
    current = process_birth(pid)
    return current is not None and current == birth


class Mutex:
    def __init__(self, root):
        name = sha(os.path.normcase(str(Path(root).resolve())).encode("utf-8"))
        self.acquired = False
        self.abandoned = False
        if os.name == "nt":
            self.k = ctypes.WinDLL("kernel32", use_last_error=True)
            self.k.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
            self.k.CreateMutexW.restype = ctypes.c_void_p
            self.k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            self.k.WaitForSingleObject.restype = ctypes.c_uint32
            self.k.ReleaseMutex.argtypes = [ctypes.c_void_p]
            self.k.CloseHandle.argtypes = [ctypes.c_void_p]
            # Global namespace prevents another Windows session running this project concurrently.
            self.handle = self.k.CreateMutexW(None, False, "Global\\CourseSync_" + name)
            if not self.handle: raise Rejected("mutex_unavailable")
            result = self.k.WaitForSingleObject(self.handle, 0)
            self.acquired = result in (0, 0x80)
            self.abandoned = result == 0x80
            if result not in (0, 0x80, 0x102): raise Rejected("mutex_wait_failed")
        else:
            # macOS (M12, untested on a Mac) and development: a lock file held for the process's lifetime.
            import fcntl
            lock = Path(root) / "data" / "guard.lock"
            lock.parent.mkdir(parents=True, exist_ok=True)
            self.handle = lock.open("a+b")
            try:
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.acquired = True
            except BlockingIOError: pass

    def close(self):
        if os.name == "nt":
            if self.acquired: self.k.ReleaseMutex(self.handle)
            self.k.CloseHandle(self.handle)
        else:
            self.handle.close()
        self.acquired = False


def claim(ledger, parent_pid, parent_birth, recovery_evidence=None):
    owner = ledger.one("SELECT * FROM ownership", required=False)
    if owner and not owner["normal_closed"]:
        # The new coordinator is not allowed to assert the old one dead using PID alone.
        if same_process(owner["coordinator_pid"], owner["coordinator_started"]):
            raise Rejected("old_coordinator_still_alive")
        if same_process(owner["guard_pid"], owner["guard_started"]):
            raise Rejected("old_guard_still_alive")
        if ledger.one("SELECT 1 FROM external_actions WHERE state!='ended'", required=False):
            raise Rejected("external_action_may_be_active")
        if not recovery_evidence:
            raise Rejected("recovery_review_required")
        text(recovery_evidence)
    identity = {"coordinator_instance_id": uid("CO"), "coordinator_pid": parent_pid, "coordinator_started": parent_birth, "owner_token": uid("OWNER"), "owner_generation": owner["owner_generation"] + 1 if owner else 1, "guard_pid": os.getpid(), "guard_started": process_birth(os.getpid())}
    ledger.db.execute("BEGIN IMMEDIATE")
    try:
        if owner and not owner["normal_closed"]:
            if owner["run_id"]:
                ledger.db.execute("UPDATE runs SET state='interrupted',ended_at=?,gaps=? WHERE run_id=? AND state='running'", (now(), encoded({"recovery": recovery_evidence}).decode(), owner["run_id"]))
            # No active/unknown external actions is necessary, but prepared attempts still need explicit local review.
            ledger.db.execute("UPDATE attempts SET state='cancelled',end_observation='unknown',ended_at=? WHERE state='prepared'", (now(),))
            ledger.db.execute("UPDATE attempts SET state='unknown',end_observation='unknown' WHERE state='running'")
            ledger.db.execute("UPDATE tasks SET state='interrupted' WHERE state='running'")
            ledger.db.execute("UPDATE collection_attempts SET state='unknown' WHERE state='running'")
        values = [identity[k] for k in ("coordinator_instance_id", "coordinator_pid", "coordinator_started", "owner_token", "owner_generation", "guard_pid", "guard_started")]
        ledger.db.execute("INSERT OR REPLACE INTO ownership VALUES(1,?,?,?,?,?,?,?,NULL,NULL,0,?)", (*values, now()))
        ledger.db.execute("INSERT INTO ownership_history VALUES(?,?,?,?)", (uid("H"), identity["owner_generation"], recovery_evidence or "clean_session_start", now()))
        ledger.db.commit()
    except BaseException:
        ledger.db.rollback(); raise
    return identity


def review_recovery(ledger, review):
    """Explicit operator/tool evidence, never a TTL or data-request field.

    This records the trusted coordinator's review; Python cannot itself observe
    whether a browser/AI action ended. Missing evidence keeps the project blocked.
    """
    if not isinstance(review, dict) or set(review) != {"coordinator_end_evidence", "actions"}:
        raise Rejected("recovery_evidence_required")
    owner = ledger.one("SELECT * FROM ownership")
    if same_process(owner["coordinator_pid"], owner["coordinator_started"]) or same_process(owner["guard_pid"], owner["guard_started"]):
        raise Rejected("old_execution_still_alive")
    text(review["coordinator_end_evidence"])
    actions = ledger.db.execute("SELECT action_id FROM external_actions WHERE state!='ended'").fetchall()
    if not isinstance(review["actions"], dict) or set(review["actions"]) != {a[0] for a in actions}:
        raise Rejected("all_external_actions_need_end_evidence")
    for evidence in review["actions"].values(): text(evidence)
    ledger.db.execute("BEGIN IMMEDIATE")
    try:
        for action in actions:
            ledger.db.execute("UPDATE external_actions SET state='ended',end_evidence=? WHERE action_id=?", (review["actions"][action[0]], action[0]))
        ledger.db.execute("INSERT INTO ownership_history VALUES(?,?,?,?)", (uid("H"), owner["owner_generation"], encoded(review).decode(), now()))
        ledger.db.commit()
    except BaseException:
        ledger.db.rollback(); raise
    return review["coordinator_end_evidence"]


def run_guard(root, parent_pid, parent_birth, recovery=None):
    mutex = Mutex(root)
    ledger = None
    service = None
    reason = None
    try:
        try:
            ledger = Ledger(root, initialize=mutex.acquired)
        except Rejected as e:   # e.g. incompatible_schema: said to the caller, not lost in the guard's stderr (review 2026-12-05)
            print(encoded({"ready": False, "reason_code": e.code, "detail": e.detail}).decode(), flush=True)
            return
        if mutex.acquired:
            try:
                identity = claim(ledger, parent_pid, parent_birth, recovery)
                service = Service(ledger, identity)
            except Rejected as e: reason = e.code
        else: reason = "project_mutex_busy"
        print(encoded({"ready": True, "authorized": service is not None, "reason_code": reason, "guard_pid": os.getpid()}).decode(), flush=True)
        for line in sys.stdin.buffer:
            try:
                message = parse(line)
                if message["command"] == "query":
                    result = ledger.query(message.get("kind", "summary"), message.get("ref"))
                elif message["command"] == "close":
                    print('{"closed":true}', flush=True)
                    break
                elif message["command"] == "submit":
                    raw = base64.b64decode(message["raw"], validate=True)
                    if service:
                        result = service.submit(raw)
                    else:
                        req = parse(raw)
                        old = ledger.one("SELECT request_sha256 FROM requests WHERE request_id=?", (req.get("request_id"),), False)
                        if not old or old[0] != sha(raw): raise Rejected(reason)
                        result = ledger.receipt(req["request_id"])
                        if result is None: raise Rejected(reason)
                elif message["command"] == "next":
                    if not service: raise Rejected(reason)
                    result = service.get_next_task()
                elif message["command"] == "backup":
                    if not service: raise Rejected(reason)
                    owner = service.authority(False)
                    if owner["run_id"]: raise Rejected("backup_requires_idle_session")
                    result = ledger.backup(message["path"])
                elif message["command"] == "review_recovery":
                    if not mutex.acquired or service is not None:
                        raise Rejected("recovery_review_not_available")
                    evidence = review_recovery(ledger, message["review"])
                    identity = claim(ledger, parent_pid, parent_birth, evidence)
                    service = Service(ledger, identity)
                    result = {"authorized": True, "owner_generation": identity["owner_generation"]}
                else: raise Rejected("unknown_guard_command")
                print(encoded({"ok": True, "result": result}).decode(), flush=True)
            except Rejected as e:
                print(encoded({"ok": False, "reason_code": e.code}).decode(), flush=True)
            except (ValueError, KeyError, TypeError, sqlite3.Error, OSError):
                # No raw user text, file bodies, URLs, secrets or tracebacks in machine logs.
                print('{"ok":false,"reason_code":"storage_or_contract_error"}', flush=True)
    finally:
        if ledger:
            if service:
                owner = ledger.one("SELECT * FROM ownership", required=False)
                if owner and not owner["normal_closed"] and owner["owner_token"] == service.identity["owner_token"]:
                    if not owner["run_id"]:
                        ledger.db.execute("UPDATE ownership SET normal_closed=1")
                    else:
                        ledger.db.execute("UPDATE runs SET state='interrupted',ended_at=?,gaps=? WHERE run_id=? AND state='running'", (now(), '{"guard":"connection_closed_without_safe_finish"}', owner["run_id"]))
            ledger.close()
        mutex.close()


class Session:
    """Keep this object alive for the ENTIRE coordination round.

    Authority lives in the inherited pipe, never in a request JSON or receipt.
    Each call can return while the child continues to hold the Windows mutex.
    """
    def __init__(self, root, recovery_evidence=None):
        launcher = Path(__file__).resolve().parents[2] / "scripts" / "coursesync.py"
        args = [sys.executable, str(launcher), "--root", str(Path(root).resolve()), "_guard", "--parent-pid", str(os.getpid()), "--parent-birth", process_birth(os.getpid())]
        if recovery_evidence: args.extend(["--recovery-evidence", recovery_evidence])
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags)
        line = self.process.stdout.readline()
        if not line:
            self.process.wait(timeout=5)
            raise Rejected("guard_start_failed")
        self.ready = parse(line)
        self.run_id = None
        if self.ready.get("ready") is False:   # the ledger could not be opened: its own reason, e.g. "run migrate"
            self.process.wait(timeout=10)
            for stream in (self.process.stdin, self.process.stdout, self.process.stderr): stream.close()
            raise Rejected(self.ready.get("reason_code") or "guard_start_failed", self.ready.get("detail") or "")

    def call(self, message):
        self.process.stdin.write(encoded(message) + b"\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line: raise Rejected("guard_connection_lost")
        result = parse(line)
        if result.get("ok") is False: raise Rejected(result["reason_code"])
        return result.get("result", result)

    def submit_raw(self, raw):
        result = self.call({"command": "submit", "raw": base64.b64encode(raw).decode("ascii")})
        if result.get("run_id"): self.run_id = result["run_id"]
        return result

    def submit(self, operation, **fields):
        body = {"contract_version": 1, "request_id": uid("J"), "operation": operation, **fields}
        if operation != "begin_run": body.setdefault("run_id", self.run_id)
        return self.submit_raw(encoded(body))

    def close(self):
        if self.process.poll() is None:
            try:
                self.call({"command": "close"})
            finally:
                self.process.stdin.close()
                self.process.wait(timeout=10)
        if not self.process.stdin.closed:
            self.process.stdin.close()
        self.process.stdout.close()
        self.process.stderr.close()

    def __enter__(self): return self
    def __exit__(self, *args): self.close()

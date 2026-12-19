"""One opt-in, least-privilege Windows task per installation and user."""
import csv
import hashlib
import os
import subprocess
import tempfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from .broker import SyncError


def definition(folder, user, at):
    # Use a local wall-clock trigger (no UTC suffix) so daylight saving is automatic.
    python = folder / ".venv" / "Scripts" / "pythonw.exe"
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Read-only Meridian portfolio refresh</Description></RegistrationInfo>
  <Triggers><CalendarTrigger>
    <StartBoundary>{date.today().isoformat()}T{escape(at)}:00</StartBoundary>
    <Enabled>true</Enabled><ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
  </CalendarTrigger></Triggers>
  <Principals><Principal id="Owner">
    <UserId>{escape(user)}</UserId><LogonType>InteractiveToken</LogonType>
    <RunLevel>LeastPrivilege</RunLevel>
  </Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT30M</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Owner"><Exec>
    <Command>{escape(str(python))}</Command>
    <Arguments>-B -m meridian --sync-daily</Arguments>
    <WorkingDirectory>{escape(str(folder))}</WorkingDirectory>
  </Exec></Actions>
</Task>"""


def configure(folder, at):
    if os.name != "nt":
        raise SyncError("Daily scheduling requires Windows Task Scheduler.")
    system = Path(os.environ["SystemRoot"]) / "System32"
    folder = folder.resolve()
    options = dict(creationflags=subprocess.CREATE_NO_WINDOW, timeout=25,
                   stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    try:
        raw = subprocess.check_output([system / "whoami.exe", "/user", "/fo", "csv", "/nh"], **options)
        sid = next(csv.reader([raw.decode("ascii", errors="ignore").strip()]))[-1]
        if not sid.startswith("S-1-"):
            raise ValueError
        token = hashlib.sha256((sid + str(folder).casefold()).encode()).hexdigest()[:16]
        name = "Meridian Daily Sync " + token
        tool = system / "schtasks.exe"
        if not at:
            # A removed task should not prevent the user from disabling daily sync.
            result = subprocess.run([tool, "/Delete", "/TN", name, "/F"], stdout=subprocess.DEVNULL, **options)
            if result.returncode:
                listing = subprocess.check_output([tool, "/Query", "/FO", "CSV", "/NH"], **options)
                if not listing or name.encode() in listing:
                    raise SyncError("Could not remove the daily sync task. Check Windows Task Scheduler.")
            return
        if not (folder / ".venv" / "Scripts" / "pythonw.exe").is_file():
            raise SyncError("Create the Meridian .venv before enabling a daily task.")
        with tempfile.TemporaryDirectory() as tmp:
            xml = Path(tmp) / "task.xml"
            xml.write_text(definition(folder, sid, at), encoding="utf-16")
            subprocess.run([tool, "/Create", "/TN", name, "/XML", xml, "/F"],
                           stdout=subprocess.DEVNULL, check=True, **options)
    except (subprocess.SubprocessError, OSError, ValueError, IndexError, StopIteration, csv.Error):
        raise SyncError("Windows could not update the daily task. Check Task Scheduler. "
                        "Manual and on-open sync remain available.") from None

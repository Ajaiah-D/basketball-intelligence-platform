' Starts the weekly refresh with no console window, for Windows Task Scheduler.
' Run directly by python.exe, the task opens a visible terminal at 6 AM. Window style 0
' gives python a hidden console instead, and the child processes it starts (dbt, git,
' python -m ...) share that hidden console, so none of them flash a window either.
' (pythonw.exe would not do: it has no console, so every console child would open its own.)
'
' Waits for Python to exit and passes its exit code back, so Task Scheduler's
' "Last Run Result" still shows whether the refresh passed.
'
' Task action: wscript.exe "<repo>\scripts\run_hidden.vbs"
' Any arguments are passed on to weekly_refresh.py (e.g. --no-publish).

Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(fso.GetParentFolderName(WScript.ScriptFullName))
sh.CurrentDirectory = root
args = ""
For Each a In WScript.Arguments
    args = args & " """ & a & """"
Next
rc = sh.Run("""" & root & "\.venv\Scripts\python.exe"" scripts\weekly_refresh.py" & args, 0, True)
WScript.Quit rc

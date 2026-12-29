' Startet die Oberflaeche ohne Konsolenfenster.
' Windows Terminal ignoriert -WindowStyle Hidden, deshalb dieser Umweg.
Set fso = CreateObject("Scripting.FileSystemObject")
verzeichnis = fso.GetParentFolderName(WScript.ScriptFullName)
Set shell = CreateObject("WScript.Shell")
shell.CurrentDirectory = verzeichnis
shell.Run "pythonw.exe """ & verzeichnis & "\app.py""", 0, False

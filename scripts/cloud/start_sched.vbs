' Alan cloud scheduler - launch without console window
' Used by Windows Task Scheduler / startup shortcut.
Option Explicit

Dim fso, sh, here, pyw, cands, i, cmd
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh  = CreateObject("WScript.Shell")

here = fso.GetParentFolderName(WScript.ScriptFullName)

pyw = ""
cands = Array( _
    "C:\Users\Administrator\AppData\Local\Programs\Python\Python312\pythonw.exe", _
    "D:\@kaifa\PeiYin\GPT-SoVITS\.venv\Scripts\pythonw.exe", _
    "pythonw.exe")

For i = 0 To UBound(cands)
    If pyw = "" Then
        If InStr(cands(i), "\") = 0 Then
            pyw = cands(i)                      ' bare name, let PATH resolve
        ElseIf fso.FileExists(cands(i)) Then
            pyw = cands(i)
        End If
    End If
Next

If pyw = "" Then
    WScript.Quit 1
End If

sh.CurrentDirectory = here
cmd = """" & pyw & """ """ & here & "\sched.py"" watch"
' 0 = hidden window, False = do not wait
sh.Run cmd, 0, False

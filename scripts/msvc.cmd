@echo off
rem Runs the given command inside the latest Visual Studio developer environment
rem (x64), so cl.exe is on PATH. Usage: scripts\msvc.cmd cmake --preset msvc
setlocal

set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" (
    echo msvc.cmd: vswhere.exe not found at "%VSWHERE%" 1>&2
    exit /b 1
)

set "VSINSTALL="
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSINSTALL=%%i"
if not defined VSINSTALL (
    echo msvc.cmd: no Visual Studio installation with the C++ x64 tools found 1>&2
    exit /b 1
)

rem VsDevCmd.bat calls vswhere.exe by bare name; put it on PATH to avoid a spurious error.
set "PATH=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer;%PATH%"
call "%VSINSTALL%\Common7\Tools\VsDevCmd.bat" -arch=x64 -host_arch=x64 -no_logo >nul
if errorlevel 1 (
    echo msvc.cmd: VsDevCmd.bat failed 1>&2
    exit /b 1
)

%*
exit /b %ERRORLEVEL%

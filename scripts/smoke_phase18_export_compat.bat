@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%" || exit /b 1
call "%ROOT%\activate_env.bat"
if errorlevel 1 goto fail

call :run python run.py pipeline make --mode marketing_mix --report outputs\reports\test_video_report.json --output-name export_compat
if errorlevel 1 goto fail

call :run python run.py video probe -i outputs\videos\export_compat_preview.mp4
if errorlevel 1 goto fail

echo [OK] smoke_phase18_export_compat completed.
popd & endlocal & exit /b 0

:run
echo [RUN] %*
%*
if errorlevel 1 goto fail
exit /b 0

:fail
echo [FAIL] smoke_phase18_export_compat failed.
popd & endlocal & exit /b 1

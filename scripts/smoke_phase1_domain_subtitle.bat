@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%" || exit /b 1

call "%ROOT%\activate_env.bat"
if errorlevel 1 goto fail

call :run python run.py assets prune
if errorlevel 1 goto fail

call :run python run.py assets scan --dir assets\local
if errorlevel 1 goto fail

call :run python run.py assets stats
if errorlevel 1 goto fail

call :run python run.py assets debug-match --query "short drama dialogue" --media-type video --asset-domain short_drama --top-k 10
if errorlevel 1 goto fail

call :run python run.py rewrite -a outputs\reports\real_test_report.json -o real_storyboard_packaged_v2 --nick "short_drama" --asset-domain short_drama 2>&1
if errorlevel 1 (
    echo [WARN] Using test_video_report.json fallback
    call :run python run.py rewrite -a outputs\reports\test_video_report.json -o real_storyboard_packaged_v2 --nick "short_drama" --asset-domain short_drama
    if errorlevel 1 goto fail
)

call :run python run.py storyboard inspect -s outputs\storyboards\real_storyboard_packaged_v2.json
if errorlevel 1 goto fail

call :run python run.py storyboard lint -s outputs\storyboards\real_storyboard_packaged_v2.json
if errorlevel 1 goto fail

call :run python run.py edit -s outputs\storyboards\real_storyboard_packaged_v2.json -o outputs\videos --preview --use-assets --asset-domain short_drama
if errorlevel 1 goto fail

echo.
echo [OK] smoke_phase1_domain_subtitle completed.
popd
endlocal
exit /b 0

:run
echo.
echo [RUN] %*
%*
exit /b %ERRORLEVEL%

:fail
echo.
echo [FAIL] smoke_phase1_domain_subtitle failed.
popd
endlocal
exit /b 1

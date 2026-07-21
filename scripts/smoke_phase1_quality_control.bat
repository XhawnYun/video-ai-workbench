@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%" || exit /b 1

call "%ROOT%\activate_env.bat"
if errorlevel 1 goto fail

call :run python run.py assets lint --asset-domain short_drama
if errorlevel 1 goto fail

call :run python run.py rewrite -a outputs\reports\real_test_report.json -o qc_commentary --mode short_drama_commentary --asset-domain short_drama 2>&1
if errorlevel 1 (
    echo [WARN] Using test_video_report.json fallback
    call :run python run.py rewrite -a outputs\reports\test_video_report.json -o qc_commentary --mode short_drama_commentary --asset-domain short_drama
    if errorlevel 1 goto fail
)

call :run python run.py storyboard inspect -s outputs\storyboards\qc_commentary.json
if errorlevel 1 goto fail

call :run python run.py storyboard lint -s outputs\storyboards\qc_commentary.json
if errorlevel 1 goto fail

call :run python run.py edit -s outputs\storyboards\qc_commentary.json -o outputs\videos --preview --use-assets --asset-domain short_drama --subtitle-policy cover_source --audio-policy mute_assets --bgm-volume 0.08
if errorlevel 1 goto fail

call :run python run.py video probe -i outputs\videos\qc_commentary_preview.mp4
if errorlevel 1 goto fail

echo.
echo [OK] smoke_phase1_quality_control completed.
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
echo [FAIL] smoke_phase1_quality_control failed.
popd
endlocal
exit /b 1

@echo off
setlocal
set "ROOT=%~dp0.."
pushd "%ROOT%" || exit /b 1
call "%ROOT%\activate_env.bat"
if errorlevel 1 goto fail

call :run python -m py_compile src/assets/searcher.py
if errorlevel 1 goto fail

call :run python run.py assets reset
if errorlevel 1 goto fail

call :run python run.py assets scan --dir assets\production
if errorlevel 1 goto fail

call :run python run.py assets scan --dir assets\bgm
if errorlevel 1 goto fail

call :run python run.py assets scan --dir assets\sfx
if errorlevel 1 goto fail

call :run python run.py assets stats
if errorlevel 1 goto fail

call :run python run.py assets index --library production --media-type video --limit 999
if errorlevel 1 goto fail

call :run python run.py assets debug-match --query "short drama dialogue conflict" --media-type video --asset-domain short_drama --prefer-tag dialogue,conflict,reaction --exclude-tag fitness,scenery,test --library production --top-k 10
if errorlevel 1 goto fail

call :run python run.py pipeline make --mode raw_mix --report outputs\reports\test_video_report.json --output-name fix_raw
if errorlevel 1 goto fail

call :run python run.py pipeline make --mode short_drama_commentary --report outputs\reports\test_video_report.json --output-name fix_commentary
if errorlevel 1 goto fail

call :run python run.py pipeline make --mode marketing_mix --report outputs\reports\test_video_report.json --output-name fix_marketing
if errorlevel 1 goto fail

echo [OK] smoke_phase18_fix completed.
popd & endlocal & exit /b 0

:run
echo [RUN] %*
%*
if errorlevel 1 goto fail
exit /b 0

:fail
echo [FAIL] smoke_phase18_fix failed.
popd & endlocal & exit /b 1

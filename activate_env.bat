@echo off
set "PROJECT_ROOT=D:\video-ai-workbench"
set "PIP_CACHE_DIR=D:\pip_cache"
set "TORCH_HOME=D:\model_cache\torch"
set "HF_HOME=D:\model_cache\huggingface"
set "HUGGINGFACE_HUB_CACHE=D:\model_cache\huggingface"
set "WHISPER_CACHE_DIR=D:\model_cache\whisper"
set "TEMP=D:\temp"
set "TMP=D:\temp"
set "TMPDIR=D:\temp"
set "IMAGEIO_FFMPEG_EXE=D:\video-ai-workbench\tools\ffmpeg.exe"

if not exist "D:\pip_cache" mkdir "D:\pip_cache" >nul 2>nul
if not exist "D:\model_cache\torch" mkdir "D:\model_cache\torch" >nul 2>nul
if not exist "D:\model_cache\huggingface" mkdir "D:\model_cache\huggingface" >nul 2>nul
if not exist "D:\model_cache\whisper" mkdir "D:\model_cache\whisper" >nul 2>nul
if not exist "D:\temp" mkdir "D:\temp" >nul 2>nul
if not exist "%PROJECT_ROOT%\data" mkdir "%PROJECT_ROOT%\data" >nul 2>nul
if not exist "%PROJECT_ROOT%\outputs" mkdir "%PROJECT_ROOT%\outputs" >nul 2>nul
if not exist "%PROJECT_ROOT%\assets" mkdir "%PROJECT_ROOT%\assets" >nul 2>nul

if exist "%PROJECT_ROOT%\.env" (
    echo [env] Loading .env file
    for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%PROJECT_ROOT%\.env") do (
        if /I "%%A"=="DEEPSEEK_API_KEY" if not defined DEEPSEEK_API_KEY set "DEEPSEEK_API_KEY=%%B"
        if /I "%%A"=="OPENAI_API_KEY" if not defined OPENAI_API_KEY set "OPENAI_API_KEY=%%B"
    )
) else (
    echo [env] No .env file found. Copy .env.template to .env and fill keys.
)

echo.
echo ============================================================
echo   Environment Summary
echo ============================================================
echo   PROJECT_ROOT       = %PROJECT_ROOT%
echo   PIP_CACHE_DIR      = %PIP_CACHE_DIR%
echo   TORCH_HOME         = %TORCH_HOME%
echo   HF_HOME            = %HF_HOME%
echo   WHISPER_CACHE_DIR  = %WHISPER_CACHE_DIR%
echo   TEMP               = %TEMP%
echo   IMAGEIO_FFMPEG_EXE = %IMAGEIO_FFMPEG_EXE%
if defined DEEPSEEK_API_KEY (
    echo   DEEPSEEK_API_KEY   = SET
) else (
    echo   DEEPSEEK_API_KEY   = NOT SET
)
if defined OPENAI_API_KEY (
    echo   OPENAI_API_KEY     = SET
) else (
    echo   OPENAI_API_KEY     = NOT SET
)
echo ============================================================
echo.
echo Environment ready.
exit /b 0

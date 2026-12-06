@echo off
setlocal
cd /d "%~dp0"

rem 清掉外部注入的 Python 变量，避免解释器互相污染
set PYTHONHOME=
set PYTHONPATH=

echo ============================================
echo   IT 运维工单 - CV 识别服务
echo ============================================
echo.

if exist ".venv\Scripts\python.exe" goto RUN

echo [1/2] 首次运行，正在创建虚拟环境...
set "PYEXE="
where py >nul 2>nul && set "PYEXE=py -3"
if not defined PYEXE where python >nul 2>nul && set "PYEXE=python"
if not defined PYEXE for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do set "PYEXE=%%D\python.exe"
if not defined PYEXE if exist "%USERPROFILE%\anaconda3\python.exe" set "PYEXE=%USERPROFILE%\anaconda3\python.exe"
if not defined PYEXE if exist "%USERPROFILE%\miniconda3\python.exe" set "PYEXE=%USERPROFILE%\miniconda3\python.exe"
if not defined PYEXE (
    echo [错误] 未找到 Python，请安装 Python 3.12 并勾选 Add Python to PATH，
    echo        或改用 Docker 方式启动（见 使用说明.md）。
    pause
    exit /b 1
)

%PYEXE% -m venv .venv
if errorlevel 1 (
    echo [错误] 创建虚拟环境失败。
    pause
    exit /b 1
)

echo [2/2] 安装依赖，首次约 1-2 分钟...
".venv\Scripts\python.exe" -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络后重试。
    pause
    exit /b 1
)

:RUN
echo.
echo 正在启动服务，首次加载模型约 3-5 秒...
echo   接口文档: http://127.0.0.1:8001/docs
echo   健康检查: http://127.0.0.1:8001/api/cv/health
echo 使用浏览器打开上面的地址即可上传图片。
echo 停止服务: Ctrl+C，或直接关闭本窗口。
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8001

echo.
echo 服务已停止。
pause
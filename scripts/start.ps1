# =====================================================================
#  OpsTriage 一键启动脚本
#  作用：检测运行环境 -> 缺什么装什么 -> 依次拉起 CV / NLP / 主服务
#  用法：双击项目根目录的「启动.bat」，或在 PowerShell 里执行本脚本
#  参数：-CheckOnly   只检测并安装环境，不启动服务
#        -NoBrowser   启动完成后不自动打开浏览器
# =====================================================================
param(
    [switch]$CheckOnly,
    [switch]$NoBrowser
)

# 用 Continue：大量调用外部命令（java / pip / mysql），失败由 $LASTEXITCODE 显式判断
$ErrorActionPreference = 'Continue'

# 脚本在 scripts\ 下，项目根目录是上一级
$Root    = Split-Path -Parent $PSScriptRoot
$CvDir   = Join-Path $Root 'IT-cv'
$NlpDir  = Join-Path $Root 'IT-nlp'
$AppDir  = Join-Path $Root 'IT-backend'
$EnvFile = Join-Path $AppDir '.env.local'
$PipMirror = 'https://pypi.tuna.tsinghua.edu.cn/simple'

# 服务端口
$CvPort   = 8001
$NlpPort  = 8002
$AppPort  = 8080

# ---------------------------- 输出辅助 ----------------------------
function Step($text)  { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Ok($text)    { Write-Host "    [OK] $text" -ForegroundColor Green }
function Warn($text)  { Write-Host "    [!]  $text" -ForegroundColor Yellow }
function Fail($text)  {
    Write-Host ""
    Write-Host "[失败] $text" -ForegroundColor Red
    Write-Host ""
    Read-Host "按回车键退出"
    exit 1
}

# ---------------------------- 通用检测 ----------------------------
function Test-Port([int]$Port) {
    try {
        $c = New-Object System.Net.Sockets.TcpClient
        $c.Connect('127.0.0.1', $Port)
        $c.Close()
        return $true
    } catch { return $false }
}

# 轮询 HTTP 接口，直到返回 200 或超时
function Wait-Http([string]$Url, [int]$TimeoutSec, [string]$Name) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($resp.StatusCode -eq 200) { return $true }
        } catch { }
        Start-Sleep -Milliseconds 800
    }
    return $false
}

# ---------------------------- 1. Java ----------------------------
function Check-Java {
    Step '检测 Java 运行环境'
    $java = Get-Command java -ErrorAction SilentlyContinue
    if (-not $java) {
        Fail "未找到 java。请安装 JDK 17 或更高版本（https://adoptium.net），安装后重新运行。"
    }
    # 走 cmd /c 拿纯文本，避免 PowerShell 把 java 的 stderr 当成错误记录
    $line = (& cmd.exe /c "java -version 2>&1" | Select-Object -First 1) -join ''
    if ($line -match '"(?<v>\d+)') {
        $major = [int]$Matches['v']
        if ($major -lt 17) {
            Fail "Java 版本过低（当前 $major），主服务需要 JDK 17 及以上。"
        }
        Ok "Java $major（$($java.Source)）"
    } else {
        Ok "java 已安装"
    }
}

# ---------------------------- 2. MySQL ----------------------------
function Ensure-MySql {
    Step '检测 MySQL'
    if (Test-Port 3306) { Ok '3306 端口已监听'; return }

    # 没监听就尝试拉起本机 MySQL 服务（需要管理员权限，启动.bat 已处理提权）
    $svc = Get-Service -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '^(MySQL|MariaDB)' } | Select-Object -First 1
    if (-not $svc) {
        Fail "没有检测到 MySQL 服务，也没占用 3306 端口。请先安装 MySQL 8+，或手动启动你的 MySQL。"
    }
    if ($svc.Status -ne 'Running') {
        Warn "MySQL 服务 $($svc.Name) 未运行，正在启动……"
        try {
            Start-Service -Name $svc.Name -ErrorAction Stop
        } catch {
            Fail "启动 MySQL 服务失败：$($_.Exception.Message)`n请以管理员身份运行「启动.bat」，或在服务管理器里手动启动 $($svc.Name)。"
        }
    }
    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Seconds 1
        if (Test-Port 3306) { Ok "MySQL 服务 $($svc.Name) 已启动"; return }
    }
    Fail "MySQL 服务已启动但 3306 仍不可达，请检查 my.ini 里的端口配置。"
}

# ---------------------------- 3. 数据库账号 ----------------------------
# 首次运行把账号口令存到 IT-backend\.env.local（已在 .gitignore 中），之后不再询问
function Load-DbConfig {
    $cfg = @{ DB_HOST = '127.0.0.1'; DB_PORT = '3306'; DB_USER = 'root'; DB_PASSWORD = ''; Configured = $false }
    if (Test-Path -LiteralPath $EnvFile) {
        Get-Content -LiteralPath $EnvFile -Encoding UTF8 | ForEach-Object {
            if ($_ -match '^\s*([A-Z_]+)\s*=\s*(.*)$') {
                $cfg[$Matches[1]] = $Matches[2].Trim()
                if ($Matches[1] -eq 'DB_PASSWORD') { $cfg.Configured = $true }
            }
        }
    }
    return $cfg
}

# 拼 mysql 客户端参数：密码为空时不传 -p，否则 mysql 会停下来等输入
function Get-MysqlArgs($cfg) {
    $a = @('-h', $cfg.DB_HOST, '-P', $cfg.DB_PORT, '-u', $cfg.DB_USER)
    if ($cfg.DB_PASSWORD -ne '') { $a += "-p$($cfg.DB_PASSWORD)" }
    return $a
}

function Save-DbConfig($cfg) {
    $lines = @(
        '# 由「启动.bat」自动生成，保存本机数据库账号，请勿提交到仓库',
        "DB_HOST=$($cfg.DB_HOST)",
        "DB_PORT=$($cfg.DB_PORT)",
        "DB_USER=$($cfg.DB_USER)",
        "DB_PASSWORD=$($cfg.DB_PASSWORD)"
    )
    Set-Content -LiteralPath $EnvFile -Value $lines -Encoding UTF8
}

# 用 mysql 客户端验证账号，返回 $true/$false；没装客户端则返回 $null（跳过校验）
function Test-DbLogin($cfg) {
    $cli = Get-Command mysql -ErrorAction SilentlyContinue
    if (-not $cli) { return $null }
    $out = & $cli.Source @(Get-MysqlArgs $cfg) -e 'SELECT 1;' 2>&1
    return ($LASTEXITCODE -eq 0)
}

function Ensure-Database($cfg) {
    Step '检测数据库账号与 it_ticket 库'

    # 没配置文件就询问；输错了允许重试三次，成功才存盘
    $login = $null
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        if (-not $cfg.Configured) {
            if ($attempt -eq 1) {
                Write-Host '    需要 MySQL 账号密码（项目默认口令 password 通常对不上）。'
                Write-Host "    填对一次后会保存到 $EnvFile，之后不再询问。"
            } else {
                Write-Host "    第 $attempt 次填写：" -ForegroundColor Yellow
            }
            $u = Read-Host '    MySQL 用户名（回车用 root）'
            if (-not [string]::IsNullOrWhiteSpace($u)) { $cfg.DB_USER = $u.Trim() }
            $sec = Read-Host '    MySQL 密码（没有密码直接回车）' -AsSecureString
            $cfg.DB_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto(
                [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
        }

        $login = Test-DbLogin $cfg
        if ($login -ne $false) { break }

        Warn "登录失败：$($cfg.DB_USER)@$($cfg.DB_HOST):$($cfg.DB_PORT)"
        $cfg.Configured = $false
    }

    if ($login -eq $false) {
        Fail "数据库登录失败（$($cfg.DB_USER)@$($cfg.DB_HOST):$($cfg.DB_PORT)），已试 3 次。`n请确认 MySQL 账号密码；如果 MySQL 不在默认地址，先手动写好 $EnvFile 再运行。"
    }
    if ($login -eq $null) {
        Warn '未找到 mysql 客户端，跳过登录与建库校验，交给主服务自己连接'
        Save-DbConfig $cfg
        return
    }

    Save-DbConfig $cfg
    Ok "数据库账号可用（$($cfg.DB_USER)@$($cfg.DB_HOST):$($cfg.DB_PORT)）"

    # 库不存在、表不全、或表在但没有任何账号，都算“没初始化好”，要重新导入。
    # 建表脚本已改成幂等的（CREATE TABLE IF NOT EXISTS + INSERT IGNORE），重复导入不会覆盖已有数据。
    $cli = (Get-Command mysql).Source
    $dbExists = & $cli @(Get-MysqlArgs $cfg) -N -e "SHOW DATABASES LIKE 'it_ticket';" 2>$null
    $needImport = [string]::IsNullOrWhiteSpace(($dbExists -join ''))
    $reason = '未发现 it_ticket 库'

    if (-not $needImport) {
        $tableCount = & $cli @(Get-MysqlArgs $cfg) -N -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='it_ticket';" 2>$null
        $userCount  = & $cli @(Get-MysqlArgs $cfg) -N -e "SELECT COUNT(*) FROM it_ticket.sys_user;" 2>$null
        if ([string]::IsNullOrWhiteSpace(($tableCount -join '')) -or [int]$tableCount -lt 9) {
            $needImport = $true
            $reason = "it_ticket 库里只有 $tableCount 张表，结构不完整"
        } elseif ([string]::IsNullOrWhiteSpace(($userCount -join '')) -or [int]$userCount -eq 0) {
            $needImport = $true
            $reason = 'it_ticket 库存在但没有任何账号（上次导入可能中断了）'
        }
    }

    if ($needImport) {
        Warn "$reason，正在导入建表脚本……"
        $sql = Join-Path $AppDir 'sql\it_ticket.sql'
        if (-not (Test-Path -LiteralPath $sql)) { Fail "找不到建表脚本：$sql" }
        $old = $env:MYSQL_PWD
        $env:MYSQL_PWD = $cfg.DB_PASSWORD
        try {
            # 2>&1 收进变量，出错时把 mysql 的报错原样打出来，而不是只丢一句“导入失败”
            $importOut = Get-Content -LiteralPath $sql -Encoding UTF8 | & $cli @(Get-MysqlArgs $cfg) 2>&1
            if ($LASTEXITCODE -ne 0) {
                $detail = ($importOut | Select-Object -Last 5) -join "`n"
                throw "mysql 导入失败，退出码 $LASTEXITCODE`n$detail"
            }
        } catch {
            Fail "导入建表脚本失败：$($_.Exception.Message)"
        } finally {
            $env:MYSQL_PWD = $old
        }
        Ok 'it_ticket 库已创建并写入初始数据'
    } else {
        Ok 'it_ticket 库已存在且已初始化'
    }
}

# ---------------------------- 4. CV 运行环境 ----------------------------
function Find-BasePython {
    foreach ($cand in @('py -3.12', 'py -3', 'python')) {
        $parts = $cand.Split(' ')
        $exe = Get-Command $parts[0] -ErrorAction SilentlyContinue
        if (-not $exe) { continue }
        $extra = @()
        if ($parts.Count -gt 1) { $extra += $parts[1] }
        $v = & $exe.Source @extra -c "import sys; print(sys.version_info[0]*100+sys.version_info[1])" 2>$null
        if ($LASTEXITCODE -eq 0 -and [int]$v -ge 310) {
            return @{ Exe = $exe.Source; Args = $extra }
        }
    }
    return $null
}

function Ensure-CvEnv {
    Step '检测 CV 服务运行环境'
    $venvPy = Join-Path $CvDir '.venv\Scripts\python.exe'
    $ready = $false

    # 直接跑一次导入：能过说明 venv 可用（venv 从别的机器拷来会指向不存在的基底解释器）
    if (Test-Path -LiteralPath $venvPy) {
        & $venvPy -c "import fastapi, uvicorn, onnxruntime, cv2, numpy" 2>$null
        if ($LASTEXITCODE -eq 0) { $ready = $true }
    }

    if ($ready) { Ok 'CV 依赖已就绪（复用 IT-cv\.venv）'; return }

    if (Test-Path -LiteralPath (Join-Path $CvDir '.venv')) {
        Warn '已有 .venv 不可用（可能来自其他机器），删除后重建'
        Remove-Item -LiteralPath (Join-Path $CvDir '.venv') -Recurse -Force
    }

    $base = Find-BasePython
    if (-not $base) {
        Fail "没有找到可用的 Python 3.10+。请安装 Python 3.12（https://www.python.org/downloads/），安装时勾选 Add Python to PATH。"
    }
    Ok "使用 Python：$($base.Exe) $($base.Args -join ' ')"

    Warn '正在创建虚拟环境 IT-cv\.venv ……'
    & $base.Exe @($base.Args) -m venv (Join-Path $CvDir '.venv')
    if ($LASTEXITCODE -ne 0) { Fail '创建虚拟环境失败' }

    Warn '正在安装 CV 依赖（首次约 1-3 分钟，取决于网络）……'
    & $venvPy -m pip install --upgrade pip -i $PipMirror --quiet
    & $venvPy -m pip install -r (Join-Path $CvDir 'requirements.txt') -i $PipMirror
    if ($LASTEXITCODE -ne 0) { Fail '安装 CV 依赖失败，请检查网络后重试' }

    & $venvPy -c "import fastapi, uvicorn, onnxruntime, cv2, numpy" 2>$null
    if ($LASTEXITCODE -ne 0) { Fail 'CV 依赖安装完成但导入失败，请删除 IT-cv\.venv 后重试' }
    Ok 'CV 环境准备完成'
}

# ---------------------------- 5. NLP 运行环境 ----------------------------
function Check-NlpEnv {
    Step '检测 NLP 服务运行环境'
    $py = Join-Path $NlpDir 'runtime\python.exe'
    if (-not (Test-Path -LiteralPath $py)) {
        Fail "缺少 IT-nlp\runtime\python.exe（免安装包被删改过）。请重新解压完整的 NLP 免安装包。"
    }
    & $py -c "import fastapi, uvicorn, dotenv" 2>$null
    if ($LASTEXITCODE -ne 0) { Fail 'NLP 内置运行时依赖缺失，请重新解压 IT-nlp 目录。' }
    Ok 'NLP 内置运行时可用，无需安装'
}

# ---------------------------- 6. 主服务 ----------------------------
function Ensure-Jar {
    $jar = Join-Path $AppDir 'target\it-ticket-backend-0.0.1-SNAPSHOT.jar'
    if (Test-Path -LiteralPath $jar) { return $jar }

    Step '未找到主服务 jar，尝试构建'
    $mvnw = Join-Path $AppDir 'mvnw.cmd'
    if (-not (Test-Path -LiteralPath $mvnw)) { Fail '缺少 mvnw.cmd，请自行执行 mvn package 生成 jar。' }

    # 前端产物在 src\main\resources\static（已被 .gitignore 忽略），jar 里没有它页面就是空白。
    # 所以有 Node.js 就一起构建前端；没有 Node.js 时必须已经有构建好的 static。
    $staticIndex = Join-Path $AppDir 'src\main\resources\static\index.html'
    $hasNode = [bool](Get-Command npm -ErrorAction SilentlyContinue)
    if (-not $hasNode -and -not (Test-Path -LiteralPath $staticIndex)) {
        Fail "缺少前端构建产物，也没找到 npm。请安装 Node.js 18+（https://nodejs.org）后重试，或从已构建过的机器拷贝 IT-backend\src\main\resources\static 目录。"
    }
    if (-not $hasNode) {
        Warn '未找到 npm，跳过前端构建，直接使用已有 static 产物'
    }

    Push-Location $AppDir
    try {
        if ($hasNode) {
            # 不加 frontend.skip：让 pom 里的 exec 插件跑 npm install + npm run build
            & .\mvnw.cmd clean package -DskipTests
        } else {
            & .\mvnw.cmd clean package -DskipTests -Dfrontend.skip=true
        }
        if ($LASTEXITCODE -ne 0) { Fail '构建失败，请检查 Maven、JDK 与 Node.js 配置。' }
    } finally { Pop-Location }
    if (-not (Test-Path -LiteralPath $jar)) { Fail '构建完成但未生成 jar，请检查 target 目录。' }
    return $jar
}

# ---------------------------- 7. 启动服务 ----------------------------
# 统一在后台跑，输出写日志；起不来就把日志尾巴打出来，方便定位
function Start-ServiceProc {
    param(
        [string]   $Label,
        [string]   $Exe,
        [string[]] $ArgList,
        [string]   $WorkDir,
        [string]   $LogName,
        [int]      $Port,
        [string]   $HealthUrl,
        [int]      $TimeoutSec
    )

    if (Test-Port $Port) {
        if (Wait-Http $HealthUrl 3 $Label) { Ok "$Label 已在 $Port 端口运行，跳过"; return }
        Fail "端口 $Port 被其他程序占用，请先释放该端口再启动。"
    }

    if (-not (Get-Command $Exe -ErrorAction SilentlyContinue) -and -not (Test-Path -LiteralPath $Exe)) {
        Fail "找不到可执行文件：$Exe"
    }

    $logDir = Join-Path $Root 'logs'
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    $logFile = Join-Path $logDir "$LogName.log"
    $errFile = Join-Path $logDir "$LogName.err.log"

    Step "启动 $Label（:$Port）"
    Start-Process -FilePath $Exe -ArgumentList $ArgList -WorkingDirectory $WorkDir `
        -RedirectStandardOutput $logFile -RedirectStandardError $errFile `
        -WindowStyle Hidden | Out-Null

    if (Wait-Http $HealthUrl $TimeoutSec $Label) {
        Ok "$Label 已就绪（:$Port）"
        return
    }

    Write-Host ''
    Write-Host "---- $LogName.log 末尾 ----" -ForegroundColor DarkYellow
    if (Test-Path -LiteralPath $logFile) { Get-Content -LiteralPath $logFile -Tail 20 | Write-Host }
    if ((Test-Path -LiteralPath $errFile) -and (Get-Item -LiteralPath $errFile).Length -gt 0) {
        Write-Host "---- $LogName.err.log 末尾 ----" -ForegroundColor DarkYellow
        Get-Content -LiteralPath $errFile -Tail 20 | Write-Host
    }
    Fail "$Label $TimeoutSec 秒内未就绪，日志在 $logDir"
}

function Start-Cv {
    Start-ServiceProc -Label 'CV 识别服务' `
        -Exe (Join-Path $CvDir '.venv\Scripts\python.exe') `
        -ArgList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$CvPort") `
        -WorkDir $CvDir -LogName 'cv' -Port $CvPort `
        -HealthUrl "http://127.0.0.1:$CvPort/api/cv/health" -TimeoutSec 90
}

function Start-Nlp {
    Start-ServiceProc -Label 'NLP 判定服务' `
        -Exe (Join-Path $NlpDir 'runtime\python.exe') `
        -ArgList @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$NlpPort") `
        -WorkDir $NlpDir -LogName 'nlp' -Port $NlpPort `
        -HealthUrl "http://127.0.0.1:$NlpPort/api/nlp/health" -TimeoutSec 90
}

function Start-App($cfg, $jar) {
    # 数据库连接用命令行参数传（优先级最高）：密码为空时环境变量会被 PowerShell 直接删掉，
    # 那样 Spring 会退回 yaml 里的默认口令 password，导致连不上库
    $dbUrl = "jdbc:mysql://$($cfg.DB_HOST):$($cfg.DB_PORT)/it_ticket?useUnicode=true&characterEncoding=utf8&useSSL=false&serverTimezone=Asia/Shanghai&allowPublicKeyRetrieval=true"
    $env:AI_CV_URL  = "http://127.0.0.1:$CvPort"
    $env:AI_NLP_URL = "http://127.0.0.1:$NlpPort"

    $argList = @(
        '-jar', $jar,
        "--spring.datasource.url=$dbUrl",
        "--spring.datasource.username=$($cfg.DB_USER)",
        "--spring.datasource.password=$($cfg.DB_PASSWORD)"
    )

    Start-ServiceProc -Label '主服务' `
        -Exe 'java' -ArgList $argList `
        -WorkDir $AppDir -LogName 'backend' -Port $AppPort `
        -HealthUrl "http://127.0.0.1:$AppPort/" -TimeoutSec 120
}

# ============================ 主流程 ============================
Write-Host ''
Write-Host '==============================================' -ForegroundColor DarkCyan
Write-Host '  OpsTriage · IT 运维工单系统 一键启动' -ForegroundColor White
Write-Host '==============================================' -ForegroundColor DarkCyan

Check-Java
Ensure-MySql
$cfg = Load-DbConfig
Ensure-Database $cfg
Ensure-CvEnv
Check-NlpEnv
$jar = Ensure-Jar

if ($CheckOnly) {
    Write-Host ''
    Write-Host '环境检测完成，未启动任何服务（-CheckOnly）。' -ForegroundColor Green
    Read-Host '按回车键退出'
    exit 0
}

Start-Cv
Start-Nlp
Start-App $cfg $jar

Write-Host ''
Write-Host '----------------------------------------------' -ForegroundColor DarkCyan
Write-Host ' 启动完成' -ForegroundColor Green
Write-Host "   页面      http://localhost:$AppPort"
Write-Host "   CV 接口   http://127.0.0.1:$CvPort/docs"
Write-Host "   NLP 接口  http://127.0.0.1:$NlpPort/docs"
Write-Host '   账号      admin / 123456（首次初始化后的演示口令）'
Write-Host '----------------------------------------------' -ForegroundColor DarkCyan
Write-Host ' 三个服务已在后台运行，日志在 logs\ 目录：' -ForegroundColor Gray
Write-Host '   logs\cv.log   logs\nlp.log   logs\backend.log' -ForegroundColor Gray
Write-Host ' 关闭本窗口服务不会停；要停止服务请双击「停止.bat」。' -ForegroundColor Gray

if (-not $NoBrowser) { Start-Process "http://localhost:$AppPort" }
Read-Host '按回车键关闭本窗口（服务继续运行）'







# (salvo em UTF-8 com BOM: sem ele o PowerShell 5.1 do Windows lê os acentos errado)
# Instala o widget do Carteirada no Windows: ícone na bandeja, painel, widget na área de trabalho e avisos.
# Abre sozinho quando o Windows liga. Não precisa de conta de desenvolvedor nem de nada pago.
#
#   powershell -ExecutionPolicy Bypass -File widget\windows\instalar.ps1            instala (ou atualiza)
#   powershell -ExecutionPolicy Bypass -File widget\windows\instalar.ps1 -Remover   tira tudo
#
# O que faz: acha o Python (se não tiver, instala pelo winget), confere o WebView2 (o motor do Edge, que já vem
# no Windows 10 e 11), baixa a biblioteca do WebView2, compila o app com o compilador que já vem no Windows
# e coloca um atalho na pasta Inicializar.
param([switch]$Remover, [string]$Python = '')   # -Python: o Carteirada passa o Python que já usa
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # o Invoke-WebRequest fica lento com a barra de progresso

# o compilador de app de janela é o do Windows PowerShell (5.1); o PowerShell 7 não serve para isso
if ($PSVersionTable.PSEdition -eq 'Core') {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $MyInvocation.MyCommand.Path @(if ($Remover) { '-Remover' }) @(if ($Python) { '-Python', $Python })
    exit $LASTEXITCODE
}

$Nome = 'Carteirada Widget'
$Aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$Widget = Split-Path -Parent $Aqui
$Destino = Join-Path $env:LOCALAPPDATA 'Carteirada\Widget'
$Exe = Join-Path $Destino "$Nome.exe"
$Atalho = Join-Path ([Environment]::GetFolderPath('Startup')) "$Nome.lnk"
$NoIniciar = Join-Path ([Environment]::GetFolderPath('Programs')) "$Nome.lnk"   # aparece no menu Iniciar (e na busca)
$VersaoWebView2 = '1.0.2903.40'

function Passo($t) { Write-Host "  $t" -ForegroundColor Cyan }
function Fechar {
    Get-Process -Name $Nome -ErrorAction SilentlyContinue | Stop-Process -Force
    # o controle também: ao atualizar, o app novo sobe o controle novo; ao tirar, não sobra processo (o Carteirada segue)
    Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like '*controle.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 600
}

if ($Remover) {
    Fechar
    Remove-Item $Atalho -ErrorAction SilentlyContinue
    Remove-Item $NoIniciar -ErrorAction SilentlyContinue
    Remove-Item $Destino -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host 'Widget do Carteirada removido.'
    return
}

Write-Host ''
Write-Host 'Instalando o widget do Carteirada' -ForegroundColor White

# ---------------------------------------------------------------- 1. Python
function Achar-Python {
    # o "python" da Microsoft Store que não está instalado só abre a loja: devolve erro e fica de fora
    foreach ($tentativa in @(@('py', '-3'), @('python'), @('python3'))) {
        $cmd = Get-Command $tentativa[0] -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        $params = @($tentativa | Select-Object -Skip 1) + @('-c', 'import sys; print(sys.executable); print(sys.version_info[:2] >= (3, 10))')
        try { $saida = & $cmd.Source @params 2>$null } catch { continue }
        if ($LASTEXITCODE -eq 0 -and $saida -and $saida[1] -eq 'True' -and (Test-Path $saida[0])) { return $saida[0] }
    }
    foreach ($p in Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending) {
        return $p.FullName
    }
    return $null
}
Passo 'Procurando o Python'
if (-not ($Python -and (Test-Path $Python))) { $Python = Achar-Python }
if (-not $Python) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw 'Não achei o Python nem o winget. Instale o Python 3.12 em python.org (marque "Add to PATH") e rode de novo.'
    }
    Passo 'Instalando o Python 3.12 (winget, só para este usuário)'
    winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements | Out-Null
    $Python = Achar-Python
    if (-not $Python) { throw 'O Python foi instalado, mas não apareceu. Feche esta janela, abra outra e rode de novo.' }
}
$Pythonw = Join-Path (Split-Path $Python) 'pythonw.exe'   # o mesmo Python, sem janela preta
if (-not (Test-Path $Pythonw)) { $Pythonw = $Python }
Passo "Python: $Python"

# ---------------------------------------------------------------- 2. WebView2 (motor do Edge)
$chaveWV = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
$temWV = @("HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\$chaveWV", "HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\$chaveWV",
           "HKCU:\Software\Microsoft\EdgeUpdate\Clients\$chaveWV") |
    Where-Object { (Test-Path $_) -and ((Get-ItemProperty $_ -ErrorAction SilentlyContinue).pv -notin @($null, '', '0.0.0.0')) }
if (-not $temWV) {
    Passo 'Instalando o WebView2 da Microsoft'
    $boot = Join-Path $env:TEMP 'MicrosoftEdgeWebview2Setup.exe'
    Invoke-WebRequest 'https://go.microsoft.com/fwlink/p/?LinkId=2124703' -OutFile $boot -UseBasicParsing
    Start-Process $boot -ArgumentList '/silent /install' -Wait
}

# ---------------------------------------------------------------- 3. biblioteca do WebView2 e compilação
Fechar
New-Item -ItemType Directory -Force -Path $Destino | Out-Null
$libs = @('Microsoft.Web.WebView2.Core.dll', 'Microsoft.Web.WebView2.WinForms.dll', 'WebView2Loader.dll')
if (@($libs | Where-Object { -not (Test-Path (Join-Path $Destino $_)) }).Count -gt 0) {
    Passo "Baixando a biblioteca do WebView2 ($VersaoWebView2)"
    $pacote = Join-Path $env:TEMP "webview2-$VersaoWebView2.zip"
    Invoke-WebRequest "https://www.nuget.org/api/v2/package/Microsoft.Web.WebView2/$VersaoWebView2" -OutFile $pacote -UseBasicParsing
    $aberto = Join-Path $env:TEMP "webview2-$VersaoWebView2"
    Remove-Item $aberto -Recurse -Force -ErrorAction SilentlyContinue
    Expand-Archive $pacote -DestinationPath $aberto -Force
    $arq = switch ($env:PROCESSOR_ARCHITECTURE) { 'ARM64' { 'arm64' } 'x86' { 'x86' } default { 'x64' } }
    Copy-Item (Join-Path $aberto 'lib\net462\Microsoft.Web.WebView2.Core.dll') $Destino -Force
    Copy-Item (Join-Path $aberto 'lib\net462\Microsoft.Web.WebView2.WinForms.dll') $Destino -Force
    Copy-Item (Join-Path $aberto "runtimes\win-$arq\native\WebView2Loader.dll") $Destino -Force
}

Passo 'Compilando o app'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing, System.Web.Extensions
$refs = @(
    [System.Windows.Forms.Form].Assembly.Location,
    [System.Drawing.Point].Assembly.Location,
    [System.Web.Script.Serialization.JavaScriptSerializer].Assembly.Location,
    [System.ComponentModel.Component].Assembly.Location,   # System.dll
    (Join-Path $Destino 'Microsoft.Web.WebView2.Core.dll'),
    (Join-Path $Destino 'Microsoft.Web.WebView2.WinForms.dll')
)
Remove-Item $Exe -ErrorAction SilentlyContinue
Add-Type -TypeDefinition (Get-Content (Join-Path $Aqui 'CarteiradaWidget.cs') -Raw -Encoding UTF8) `
    -ReferencedAssemblies $refs -OutputAssembly $Exe -OutputType WindowsApplication
Copy-Item (Join-Path $Aqui 'icone.ico') $Destino -Force

# o app lê daqui onde está o Python e o controle do widget
$config = @{ python = $Pythonw; controle = (Join-Path $Widget 'controle.py'); env = @{} }
Get-ChildItem env: | Where-Object { $_.Name -like 'CARTEIRADA_*' } | ForEach-Object { $config.env[$_.Name] = $_.Value }
$config | ConvertTo-Json | Set-Content (Join-Path $Destino 'config.json') -Encoding UTF8

# ---------------------------------------------------------------- 4. abre junto com o Windows e fica no menu Iniciar
Passo 'Abrindo junto com o Windows e pondo no menu Iniciar'
$ws = New-Object -ComObject WScript.Shell
foreach ($onde in @($Atalho, $NoIniciar)) {
    $lnk = $ws.CreateShortcut($onde)
    $lnk.TargetPath = $Exe
    $lnk.WorkingDirectory = $Destino
    $lnk.IconLocation = (Join-Path $Destino 'icone.ico')
    $lnk.Description = 'Carteirada na bandeja e na área de trabalho'
    $lnk.Save()
}

Start-Process $Exe -WorkingDirectory $Destino
Write-Host ''
Write-Host 'Pronto. O Carteirada está na bandeja (perto do relógio).' -ForegroundColor Green
Write-Host 'Clique no ícone e depois na engrenagem para pôr o widget na área de trabalho.'

"""Local, foreground-only LMU headlight recognition. No screenshots on disk."""
import os
import subprocess
import threading
import time
import lmu_telemetria

# Windows PowerShell provides the WinRT bridge even in the portable Python build.
# Only a fixed message ID and capture timestamp leave this process.
SCRIPT = r"""
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Runtime.WindowsRuntime
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class GameWindow {
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
 [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out RECT r);
 [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref POINT p);
 [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr c);
 public struct RECT {public int left,top,right,bottom;}
 public struct POINT {public int x,y;}
}
'@
$null=[GameWindow]::SetThreadDpiAwarenessContext([IntPtr](-4))
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$lang=[Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | Sort-Object {if($_.LanguageTag -like 'en*'){0}elseif($_.LanguageTag -like 'hu*'){1}else{2}} | Select-Object -First 1
if(!$lang){[Console]::WriteLine('no_engine');exit}
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
$bridge=[System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object {$_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Length -eq 1 -and $_.GetGenericArguments().Length -eq 1 -and $_.GetParameters()[0].ParameterType.Name -like 'IAsyncOperation*'}|Select-Object -First 1
function Read-Operation($op,[Type]$type){
 $task=$bridge.MakeGenericMethod($type).Invoke($null,@($op))
 if(!$task.Wait(4000)){throw 'timeout'}
 $task.Result
}
function Read-Frame($mode){
 $bitmap=$graphics=$stream=$inputStream=$soft=$small=$null
 try{
  if($mode -eq 'scan'){
   $hw=[GameWindow]::GetForegroundWindow()
   [uint32]$owner=0
   $null=[GameWindow]::GetWindowThreadProcessId($hw,[ref]$owner)
   if(!$owner){return 'standby'}
   $proc=Get-Process -Id $owner -ErrorAction SilentlyContinue
   if(!$proc -or $proc.Path -ne $env:RACEDESK_OCR_GAME){return 'standby'}
   $r=New-Object GameWindow+RECT
   $pt=New-Object GameWindow+POINT
   if(![GameWindow]::GetClientRect($hw,[ref]$r) -or ![GameWindow]::ClientToScreen($hw,[ref]$pt)){return 'standby'}
   if($r.right -lt 600 -or $r.bottom -lt 360 -or $r.right*$r.bottom -gt 18000000){return 'unsupported'}
   $bitmap=[Drawing.Bitmap]::new($r.right,$r.bottom)
   $graphics=[Drawing.Graphics]::FromImage($bitmap)
   if([GameWindow]::GetForegroundWindow() -ne $hw){return 'standby'}
   $stamp=[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
   $graphics.CopyFromScreen($pt.x,$pt.y,0,0,$bitmap.Size)
   if([GameWindow]::GetForegroundWindow() -ne $hw){return 'standby'}
  }else{
   $stamp=[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
   $bitmap=[Drawing.Bitmap]::new(1920,1080)
   $graphics=[Drawing.Graphics]::FromImage($bitmap)
   $graphics.Clear([Drawing.Color]::FromArgb(20,37,56))
   $font=[Drawing.Font]::new('Arial',20,[Drawing.FontStyle]::Bold)
   $graphics.DrawString($mode,$font,[Drawing.Brushes]::White,420,150)
   $font.Dispose()
  }
  $graphics.Dispose();$graphics=$null
  $img=$bitmap
  if($bitmap.Width -gt 2304 -or $bitmap.Height -gt 1440){
   $factor=[Math]::Min(2304.0/$bitmap.Width,1440.0/$bitmap.Height)
   $small=[Drawing.Bitmap]::new($bitmap,[int]($bitmap.Width*$factor),[int]($bitmap.Height*$factor))
   $img=$small
  }
  $stream=[IO.MemoryStream]::new()
  $img.Save($stream,[Drawing.Imaging.ImageFormat]::Bmp)
  $stream.Position=0
  $inputStream=[IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($stream)
  $decoder=Read-Operation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($inputStream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $soft=Read-Operation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $res=Read-Operation ($engine.RecognizeAsync($soft)) ([Windows.Media.Ocr.OcrResult])
  $text=(($res.Text.ToUpperInvariant().Normalize([Text.NormalizationForm]::FormD) -replace '\p{M}','') -replace '[^A-Z0-9]+',' ').Trim()
  $text=$text -replace 'HEAD\s*L[I1]GHTS?','HEADLIGHTS'
  if($text -match '\bCAR [0-9]+ (?:TURN|SWITCH|DRIVING|HEADLIGHTS)'){return 'scanning'}
  if($text -match '\b(?:(?:TURN|SWITCH) ON (?:YOUR |THE )?HEADLIGHTS|(?:TURN|SWITCH) (?:YOUR |THE )?HEADLIGHTS ON|HEADLIGHTS (?:ARE )?(?:NOW )?(?:REQUIRED|TO BE SWITCHED ON|MUST BE SWITCHED ON)|DRIVING IN (?:THE )?DARK WITHOUT HEADLIGHTS)\b'){return "lights $stamp"}
  if(!$text){return 'no_text'}
  return 'scanning'
 }finally{
  foreach($obj in @($graphics,$soft,$inputStream,$stream,$small,$bitmap)){if($null -ne $obj){$obj.Dispose()}}
 }
}
[Console]::WriteLine('ready')
while($null -ne ($mode=[Console]::ReadLine())){
 try{[Console]::WriteLine([string](Read-Frame $mode))}
 catch{[Console]::WriteLine('error');if($mode -ne 'scan'){[Console]::Error.WriteLine($_.Exception.Message)}}
}
"""

def worker(path, debug=False):
    shell=os.path.join(os.environ['SystemRoot'],'System32','WindowsPowerShell','v1.0','powershell.exe')
    return subprocess.Popen([shell,'-NoProfile','-NonInteractive','-Command',SCRIPT],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=None if debug else subprocess.DEVNULL,
        env=dict(os.environ,RACEDESK_OCR_GAME=path),creationflags=subprocess.CREATE_NO_WINDOW,
        text=True,encoding="ascii",errors="replace",bufsize=1)

class Reader:
    def __init__(self,settings):
        self.settings=settings
        self.state="standby"
        self.request=None
        self.pending=None
        self.held=False
        self.clear=0
        self.last=0

    def start(self):
        threading.Thread(target=self.run,daemon=True,name="LMU OCR").start()

    def poll(self,sid,active):
        enabled=self.settings.get("lights_ocr",True)
        self.request=(sid,time.monotonic()) if active and enabled else None
        if not self.request:
            self.pending=None
            return ("standby" if enabled else "off"),None
        pending=self.pending
        if pending:
            self.pending=None
            if pending[0]==sid and 0<=time.time()-pending[1]<3:
                return self.state,pending[1]
        return self.state,None

    def result(self,sid,response):
        kind,_,stamp=response.partition(" ")
        self.state=kind if kind in ("scanning","standby","unsupported","no_text","error") else "error"
        if kind=="lights" and stamp.isdigit():
            self.state="scanning"
            at=int(stamp)/1000
            if not self.held and at-self.last>10:
                self.pending=(sid,at)
                self.last=at
            self.held=True
            self.clear=0
        elif kind=="scanning":
            self.clear+=1
            if self.clear>=3:
                self.held=False

    def run(self):
        import queue
        while True:
            proc=None
            try:
                if not self.request:
                    time.sleep(.5)
                    continue
                folder=lmu_telemetria.lmu_mappa(self.settings)
                if not folder:
                    self.state="missing"
                    time.sleep(10)
                    continue
                proc=worker(os.path.join(folder,"Le Mans Ultimate.exe"))
                replies=queue.Queue()
                def receive(p,q):
                    for line in p.stdout:
                        q.put(line.strip())
                    q.put('exit')
                threading.Thread(target=receive,args=(proc,replies),daemon=True).start()
                status=replies.get(timeout=15)
                if status!="ready":
                    self.state="no_engine" if status=="no_engine" else "error"
                    time.sleep(10)
                    continue
                last_sid=None
                idle=0
                while proc.poll() is None:
                    request=self.request
                    if not request or time.monotonic()-request[1]>2:
                        idle+=1
                        if idle>30 or not self.settings.get("lights_ocr",True):
                            break
                        time.sleep(.5)
                        continue
                    idle=0
                    sid=request[0]
                    if sid!=last_sid:
                        self.held=False
                        self.last=0
                        last_sid=sid
                    start=time.monotonic()
                    proc.stdin.write('scan\n')
                    proc.stdin.flush()
                    response=replies.get(timeout=6)
                    if self.request and self.request[0]==sid:
                        self.result(sid,response)
                    time.sleep(max(.1,(1 if self.state in ('standby','error') else .5)-(time.monotonic()-start)))
            except (OSError,ValueError,queue.Empty):
                self.state="error"
                time.sleep(3)
            finally:
                if proc:
                    proc.stdin.close()
                    try:
                        proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                    proc.stdout.close()

# Generate the long-tier icon (same design as max/mid/light: rounded square + big word + line + small text)
# Usage: powershell -ExecutionPolicy Bypass -File tools\make_long_icon.ps1
# NOTE: keep this file ASCII-only. PowerShell 5.1 reads UTF-8 without BOM as ANSI (GBK here),
#       and a Chinese comment can swallow the next line.
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing

# Output name is deliberately versioned: Explorer caches icons by path, so a renamed file
# forces a fresh render instead of showing the old cached bits.
$out = "E:\stratra\icons\long-512k.ico"
$sizes = @(16, 32, 48, 64, 128, 256)
$bg = [System.Drawing.Color]::FromArgb(255, 76, 110, 245)
$white = [System.Drawing.Color]::FromArgb(255, 255, 255, 255)

$pngs = @()
foreach ($s in $sizes) {
    $bmp = New-Object System.Drawing.Bitmap($s, $s, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
    $g.Clear([System.Drawing.Color]::Transparent)

    $k = $s / 256.0
    $r = [Math]::Max(2.0, 46.0 * $k)

    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $path.AddArc(0, 0, $r * 2, $r * 2, 180, 90)
    $path.AddArc($s - $r * 2, 0, $r * 2, $r * 2, 270, 90)
    $path.AddArc($s - $r * 2, $s - $r * 2, $r * 2, $r * 2, 0, 90)
    $path.AddArc(0, $s - $r * 2, $r * 2, $r * 2, 90, 90)
    $path.CloseFigure()
    $brushBg = [System.Drawing.SolidBrush]::new($bg)
    $g.FillPath($brushBg, $path)

    $brushFg = [System.Drawing.SolidBrush]::new($white)
    $sf = [System.Drawing.StringFormat]::new()
    $sf.Alignment = [System.Drawing.StringAlignment]::Center
    $sf.LineAlignment = [System.Drawing.StringAlignment]::Center

    $fsBig = [single][Math]::Max(5.0, 74.0 * $k)
    $fBig = [System.Drawing.Font]::new("Arial", $fsBig, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
    $rectBig = [System.Drawing.RectangleF]::new(0, [single](72 * $k), [single]$s, [single](80 * $k))
    $g.DrawString("LONG", $fBig, $brushFg, $rectBig, $sf)

    $lw = [single][Math]::Max(1.0, 5.0 * $k)
    $pen = [System.Drawing.Pen]::new($white, $lw)
    $g.DrawLine($pen, [single](52 * $k), [single](156 * $k), [single](204 * $k), [single](156 * $k))

    $fsSmall = [single][Math]::Max(3.0, 33.0 * $k)
    $fSmall = [System.Drawing.Font]::new("Arial", $fsSmall, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
    $rectSmall = [System.Drawing.RectangleF]::new(0, [single](178 * $k), [single]$s, [single](44 * $k))
    $g.DrawString("512K ctx", $fSmall, $brushFg, $rectSmall, $sf)

    $g.Dispose()
    $ms = [System.IO.MemoryStream]::new()
    $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $pngs += ,$ms.ToArray()
    $bmp.Dispose()
}

# Pack into .ico (Vista+ supports PNG payloads)
$fs = [System.IO.FileStream]::new($out, [System.IO.FileMode]::Create)
$bw = [System.IO.BinaryWriter]::new($fs)
$bw.Write([uint16]0); $bw.Write([uint16]1); $bw.Write([uint16]$sizes.Count)
$offset = 6 + 16 * $sizes.Count
for ($i = 0; $i -lt $sizes.Count; $i++) {
    $sz = $sizes[$i]
    $w = if ($sz -ge 256) { 0 } else { $sz }
    $bw.Write([byte]$w); $bw.Write([byte]$w)
    $bw.Write([byte]0); $bw.Write([byte]0)
    $bw.Write([uint16]1); $bw.Write([uint16]32)
    $bw.Write([uint32]$pngs[$i].Length); $bw.Write([uint32]$offset)
    $offset += $pngs[$i].Length
}
for ($i = 0; $i -lt $sizes.Count; $i++) { $bw.Write($pngs[$i]) }
$bw.Close(); $fs.Close()
Write-Output "wrote $out ($((Get-Item $out).Length) bytes, $($sizes.Count) frames)"

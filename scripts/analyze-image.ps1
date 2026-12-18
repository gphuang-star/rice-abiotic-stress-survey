[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ImagePath,

    [string]$OutputJson,

    [string]$MaskPath,

    [ValidateRange(320, 2400)]
    [int]$MaxWidth = 900,

    [ValidateRange(0.0, 0.45)]
    [double]$ExcludeBottomPercent = 0.0,

    [ValidateRange(2, 20)]
    [int]$NeighborRadius = 5,

    [int]$CropX = 0,

    [int]$CropY = 0,

    [int]$CropWidth = 0,

    [int]$CropHeight = 0
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $ImagePath -PathType Leaf)) {
    throw "Image not found: $ImagePath"
}

$resolvedImage = (Resolve-Path -LiteralPath $ImagePath).Path
$outputPath = if ($OutputJson) {
    [System.IO.Path]::GetFullPath($OutputJson)
} else {
    [System.IO.Path]::ChangeExtension($resolvedImage, '.metrics.json')
}

$resolvedMask = if ($MaskPath) { [System.IO.Path]::GetFullPath($MaskPath) } else { $null }

Add-Type -AssemblyName System.Drawing

if (-not ('RiceDroughtImageAnalyzer' -as [type])) {
    Add-Type -ReferencedAssemblies 'System.Drawing' -TypeDefinition @"
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;

public static class RiceDroughtImageAnalyzer
{
    public static string Analyze(
        string inputPath,
        string maskPath,
        int maxWidth,
        double excludeBottomPercent,
        int neighborRadius,
        int cropX,
        int cropY,
        int cropWidth,
        int cropHeight)
    {
        using (Bitmap source = new Bitmap(inputPath))
        {
            Rectangle sourceRectangle = new Rectangle(0, 0, source.Width, source.Height);
            if (cropWidth > 0 && cropHeight > 0)
            {
                int x = Math.Max(0, Math.Min(cropX, source.Width - 1));
                int y = Math.Max(0, Math.Min(cropY, source.Height - 1));
                int w = Math.Min(cropWidth, source.Width - x);
                int h = Math.Min(cropHeight, source.Height - y);
                sourceRectangle = new Rectangle(x, y, w, h);
            }

            int targetWidth = Math.Min(sourceRectangle.Width, maxWidth);
            int targetHeight = Math.Max(1, (int)Math.Round(sourceRectangle.Height * (double)targetWidth / sourceRectangle.Width));

            using (Bitmap bitmap = new Bitmap(targetWidth, targetHeight, PixelFormat.Format32bppArgb))
            {
                using (Graphics graphics = Graphics.FromImage(bitmap))
                {
                    graphics.InterpolationMode = InterpolationMode.HighQualityBilinear;
                    graphics.PixelOffsetMode = PixelOffsetMode.HighQuality;
                    graphics.DrawImage(source, new Rectangle(0, 0, targetWidth, targetHeight), sourceRectangle, GraphicsUnit.Pixel);
                }

                int width = bitmap.Width;
                int height = bitmap.Height;
                int pixelCount = width * height;
                int[] pixels = new int[pixelCount];
                byte[] classification = new byte[pixelCount];
                byte[] candidate = new byte[pixelCount];

                BitmapData data = bitmap.LockBits(
                    new Rectangle(0, 0, width, height),
                    ImageLockMode.ReadOnly,
                    PixelFormat.Format32bppArgb);
                try
                {
                    Marshal.Copy(data.Scan0, pixels, 0, pixelCount);
                }
                finally
                {
                    bitmap.UnlockBits(data);
                }

                int effectiveHeight = Math.Max(1, height - (int)Math.Round(height * excludeBottomPercent));

                for (int y = 0; y < effectiveHeight; y++)
                {
                    for (int x = 0; x < width; x++)
                    {
                        int index = y * width + x;
                        int value = pixels[index];
                        int b = value & 255;
                        int g = (value >> 8) & 255;
                        int r = (value >> 16) & 255;
                        int max = Math.Max(r, Math.Max(g, b));
                        int min = Math.Min(r, Math.Min(g, b));
                        int saturation = max - min;

                        bool isGreen = g > 40
                            && g > r * 1.02
                            && g > b * 1.04
                            && saturation >= 18;

                        bool isSenescent = r > b + 12
                            && (r + g) / 2.0 > 45.0
                            && saturation >= 20;

                        if (isGreen)
                        {
                            classification[index] = 1;
                        }
                        else if (isSenescent)
                        {
                            classification[index] = 2;
                        }
                    }
                }

                for (int y = 0; y < effectiveHeight; y++)
                {
                    for (int x = 0; x < width; x++)
                    {
                        int index = y * width + x;
                        if (classification[index] != 1)
                        {
                            continue;
                        }

                        int y0 = Math.Max(0, y - neighborRadius);
                        int y1 = Math.Min(effectiveHeight - 1, y + neighborRadius);
                        int x0 = Math.Max(0, x - neighborRadius);
                        int x1 = Math.Min(width - 1, x + neighborRadius);
                        int radiusSquared = neighborRadius * neighborRadius;

                        for (int yy = y0; yy <= y1; yy++)
                        {
                            int dy = yy - y;
                            for (int xx = x0; xx <= x1; xx++)
                            {
                                int dx = xx - x;
                                if (dx * dx + dy * dy <= radiusSquared)
                                {
                                    candidate[yy * width + xx] = 1;
                                }
                            }
                        }
                    }
                }

                int greenCount = 0;
                int senescentCount = 0;
                int candidateCount = 0;

                for (int index = 0; index < pixelCount; index++)
                {
                    if (candidate[index] != 0)
                    {
                        candidateCount++;
                    }

                    if (classification[index] == 1)
                    {
                        greenCount++;
                    }
                    else if (classification[index] == 2 && candidate[index] != 0)
                    {
                        senescentCount++;
                    }
                }

                int plantCount = greenCount + senescentCount;
                double greenRatio = plantCount > 0 ? (double)greenCount / plantCount : 0.0;
                double senescentRatio = plantCount > 0 ? (double)senescentCount / plantCount : 0.0;
                double coverageRatio = (double)plantCount / pixelCount;

                if (!String.IsNullOrWhiteSpace(maskPath))
                {
                    string directory = Path.GetDirectoryName(maskPath);
                    if (!String.IsNullOrWhiteSpace(directory))
                    {
                        Directory.CreateDirectory(directory);
                    }

                    using (Bitmap mask = new Bitmap(width, height, PixelFormat.Format32bppArgb))
                    {
                        int[] maskPixels = new int[pixelCount];
                        for (int index = 0; index < pixelCount; index++)
                        {
                            int color;
                            if (classification[index] == 1)
                            {
                                color = unchecked((int)0xFF1B8A35);
                            }
                            else if (classification[index] == 2 && candidate[index] != 0)
                            {
                                color = unchecked((int)0xFFD94B2B);
                            }
                            else
                            {
                                color = unchecked((int)0x00000000);
                            }
                            maskPixels[index] = color;
                        }

                        BitmapData maskData = mask.LockBits(
                            new Rectangle(0, 0, width, height),
                            ImageLockMode.WriteOnly,
                            PixelFormat.Format32bppArgb);
                        try
                        {
                            Marshal.Copy(maskPixels, 0, maskData.Scan0, pixelCount);
                        }
                        finally
                        {
                            mask.UnlockBits(maskData);
                        }

                        mask.Save(maskPath, ImageFormat.Png);
                    }
                }

                return String.Format(
                    CultureInfo.InvariantCulture,
                    "{{\"schema_version\":\"1.0\",\"image_path\":{0},\"analysis\":{{\"width\":{1},\"height\":{2},\"effective_height\":{3},\"green_pixels\":{4},\"senescent_pixels\":{5},\"plant_pixels\":{6},\"green_ratio\":{7:F6},\"senescent_ratio\":{8:F6},\"coverage_ratio\":{9:F6},\"exclude_bottom_percent\":{10:F4},\"neighbor_radius\":{11},\"crop_x\":{12},\"crop_y\":{13},\"crop_width\":{14},\"crop_height\":{15}}},\"warnings\":[]}}",
                    JsonString(inputPath),
                    width,
                    height,
                    effectiveHeight,
                    greenCount,
                    senescentCount,
                    plantCount,
                    greenRatio,
                    senescentRatio,
                    coverageRatio,
                    excludeBottomPercent,
                    neighborRadius,
                    sourceRectangle.X,
                    sourceRectangle.Y,
                    sourceRectangle.Width,
                    sourceRectangle.Height);
            }
        }
    }

    private static string JsonString(string value)
    {
        if (value == null)
        {
            return "null";
        }

        return "\"" + value
            .Replace("\\", "\\\\")
            .Replace("\"", "\\\"")
            .Replace("\r", "\\r")
            .Replace("\n", "\\n")
            .Replace("\t", "\\t") + "\"";
    }
}
"@
}

$result = [RiceDroughtImageAnalyzer]::Analyze(
    $resolvedImage,
    $resolvedMask,
    $MaxWidth,
    $ExcludeBottomPercent,
    $NeighborRadius,
    $CropX,
    $CropY,
    $CropWidth,
    $CropHeight
)

$outputDirectory = [System.IO.Path]::GetDirectoryName($outputPath)
if ($outputDirectory -and -not (Test-Path -LiteralPath $outputDirectory)) {
    New-Item -ItemType Directory -Path $outputDirectory -Force | Out-Null
}

[System.IO.File]::WriteAllText($outputPath, $result, [System.Text.UTF8Encoding]::new($false))

if ($resolvedMask) {
    $resultObject = $result | ConvertFrom-Json
    $resultObject | Add-Member -NotePropertyName 'mask_path' -NotePropertyValue $resolvedMask
    $result = $resultObject | ConvertTo-Json -Depth 6 -Compress
}

return $result
setBatchMode(true);

inputPath = "{{INPUT}}";
outputPath = "{{OUTPUT}}";
sampleId = "{{SAMPLE_ID}}";
maxWidth = {{MAX_WIDTH}};
excludeBottomPercent = {{EXCLUDE_BOTTOM}};
cropX = {{CROP_X}};
cropY = {{CROP_Y}};
cropWidth = {{CROP_WIDTH}};
cropHeight = {{CROP_HEIGHT}};

open(inputPath);
if (cropWidth > 0 && cropHeight > 0) {
    makeRectangle(cropX, cropY, cropWidth, cropHeight);
    run("Crop");
}
if (getWidth() > maxWidth) {
    newWidth = maxWidth;
    newHeight = round(getHeight() * newWidth / getWidth());
    run("Scale...", "width=" + newWidth + " height=" + newHeight + " interpolation=Bilinear average create");
}

width = getWidth();
height = getHeight();
effectiveHeight = max(1, height - round(height * excludeBottomPercent));
greenCount = 0;
senescentCount = 0;

for (y = 0; y < effectiveHeight; y++) {
    for (x = 0; x < width; x++) {
        value = getPixel(x, y);
        r = (value >> 16) & 255;
        g = (value >> 8) & 255;
        b = value & 255;
        maximum = max(r, max(g, b));
        minimum = min(r, min(g, b));
        saturation = maximum - minimum;
        isGreen = g > 40 && g > r * 1.02 && g > b * 1.04 && saturation >= 18;
        isSenescent = r > b + 12 && ((r + g) / 2) > 45 && saturation >= 20;
        if (isGreen) {
            greenCount++;
        } else if (isSenescent) {
            senescentCount++;
        }
    }
}

plantCount = greenCount + senescentCount;
if (plantCount > 0) {
    greenRatio = greenCount / plantCount;
    senescentRatio = senescentCount / plantCount;
} else {
    greenRatio = 0;
    senescentRatio = 0;
}

json = "{\"schema_version\":\"1.0\",\"tool\":\"imagej\",\"sample_id\":\"" + sampleId + "\",\"image_path\":\"" + inputPath + "\",\"green_ratio\":" + greenRatio + ",\"senescent_ratio\":" + senescentRatio + ",\"green_pixels\":" + greenCount + ",\"senescent_pixels\":" + senescentCount + ",\"plant_pixels\":" + plantCount + ",\"width\":" + width + ",\"height\":" + height + ",\"exclude_bottom_percent\":" + excludeBottomPercent + "}";
File.saveString(json, outputPath);
print(json);
# Chatroom Setup Guide

## No Database Setup Required! 

Messages and images are stored locally:
- Messages: `messages.json`
- Original images: `images/img_[id]_original.png` (lossless)
- Compressed images: `images/img_[id].jpg` (for fast display)

## Features
- ✅ Text messaging with persistence
- ✅ **Image uploading** - automatically compressed (quality: 85%)
- ✅ **Dual download options**:
  - Download Original (full quality, no loss)
  - Download Compressed (smaller file size)
- ✅ **Quality metrics shown for each image**:
  - Accuracy % (SSIM - Structural Similarity Index)
  - Visual Loss % (how much quality was lost)
  - Quality Score (PSNR in dB)
  - Compression ratio (file size reduction)
- ✅ Messages survive server restarts
- ✅ All previous messages appear on page refresh

## How it Works

1. **Upload**: User uploads image → Server stores both original and compressed versions
2. **Display**: Compressed version shown in chat (fast loading)
3. **Quality Analysis**: Metrics calculated automatically
4. **Download**: User can download original (lossless) or compressed version
5. **Comparison**: Metrics show exactly how much quality was lost

## Quality Metrics Explained

| Metric                   | Meaning                                  | Range  |
| ------------------------ | ---------------------------------------- | ------ |
| **Accuracy (SSIM)**      | How similar compressed looks to original | 0-100% |
| **Visual Loss**          | Imperceptible quality reduction          | 0-100% |
| **Quality Score (PSNR)** | Peak signal-to-noise ratio               | 0-∞ dB |
| **Compression**          | File size reduction                      | 0-100% |

**The Perfect Case:**
- Accuracy ≈ 98% (barely noticeable loss)
- Visual Loss ≈ 2% (imperceptible)
- PSNR ≈ 40+ dB (excellent quality)
- Compression ≈ 80-90% (massive file saving)

## Running the Application

1. **Install dependencies** (first time only):
   ```bash
   pip install -r requirements.txt
   ```

2. **Start the server**:
   ```bash
   python server.py
   ```

3. **Access the chat**:
   - Local: `http://localhost:5000`
   - Network: Check the console for the LAN IP address

4. **Upload an image**:
   - Select image file
   - Type optional message
   - Click Send
   - Quality metrics appear instantly
   - Download buttons show both options

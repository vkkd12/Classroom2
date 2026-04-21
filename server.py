import json
import socket
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse
import os
from PIL import Image
from io import BytesIO
import numpy as np
from skimage.metrics import structural_similarity as ssim
from scipy import signal
from scipy.io import wavfile
import wave

HOST = "0.0.0.0"
PORT = 5000
MESSAGES_FILE = "messages.json"
IMAGES_DIR = "images"

messages = []
next_id = 1


def load_messages_from_file():
    global messages, next_id
    try:
        with open(MESSAGES_FILE, "r") as f:
            messages = json.load(f)

        if messages:
            next_id = messages[-1]["id"] + 1
            print(f"Loaded {len(messages)} messages from file:")
            for msg in messages:
                print(f"  [{msg['id']}] {msg['name']}: {msg['text']}")
        else:
            print("No previous messages found")
    except FileNotFoundError:
        print("No message file found, starting fresh")
        messages = []
        next_id = 1


def save_messages_to_file():
    try:
        with open(MESSAGES_FILE, "w") as f:
            json.dump(messages, f, indent=2)
    except Exception as e:
        print(f"Error saving messages: {e}")


def save_message(name, text, image_id=None):
    global next_id
    msg = {"id": next_id, "name": name, "text": text}
    if image_id:
        msg["image_id"] = image_id
    messages.append(msg)
    next_id += 1
    save_messages_to_file()
    if image_id:
        print(f"[{msg['id']}] {name}: {text} (image_id: {image_id})")
    else:
        print(f"[{msg['id']}] {name}: {text}")
    return msg


def compress_image(image_bytes, quality=85):
    try:
        img = Image.open(BytesIO(image_bytes))
        if img.mode in ("RGBA", "LA", "P"):
            rgb_img = Image.new("RGB", img.size, (255, 255, 255))
            rgb_img.paste(img, mask=img.split()[-1] if img.mode == "RGBA" else None)
            img = rgb_img

        output = BytesIO()
        img.save(output, format="JPEG", quality=quality, optimize=True)
        output.seek(0)
        return output.getvalue()
    except Exception as e:
        print(f"Error compressing image: {e}")
        return image_bytes


def save_image(image_bytes, message_id):
    try:
        os.makedirs(IMAGES_DIR, exist_ok=True)

        original_path = os.path.join(IMAGES_DIR, f"img_{message_id}_original.png")
        with open(original_path, "wb") as f:
            f.write(image_bytes)

        compressed = compress_image(image_bytes, quality=85)
        compressed_path = os.path.join(IMAGES_DIR, f"img_{message_id}.jpg")
        with open(compressed_path, "wb") as f:
            f.write(compressed)

        metrics = calculate_image_loss(image_bytes, compressed)

        compression_ratio = (1 - len(compressed) / len(image_bytes)) * 100
        visual_loss = (1 - metrics["ssim"]) * 100

        print(
            f"Image saved: {compressed_path} (original: {len(image_bytes)} bytes -> compressed: {len(compressed)} bytes)"
        )
        print(f"  Compression ratio: {compression_ratio:.1f}%")
        print(f"  Quality metrics: SSIM={metrics['ssim']:.4f}")
        print(f"  Visual loss: {visual_loss:.2f}%")

        return {
            "id": message_id,
            "ssim": float(round(metrics["ssim"], 4)),
            "visual_loss": float(round(visual_loss, 2)),
            "compression_ratio": float(round(compression_ratio, 1)),
            "original_size": int(len(image_bytes)),
            "compressed_size": int(len(compressed)),
        }
    except Exception as e:
        print(f"Error saving image: {e}")
        return None


def calculate_image_loss(original_bytes, compressed_bytes):
    try:
        original_img = Image.open(BytesIO(original_bytes))
        compressed_img = Image.open(BytesIO(compressed_bytes))

        if original_img.mode != "RGB":
            original_img = original_img.convert("RGB")
        if compressed_img.mode != "RGB":
            compressed_img = compressed_img.convert("RGB")

        if original_img.size != compressed_img.size:
            compressed_img = compressed_img.resize(
                original_img.size, Image.Resampling.LANCZOS
            )

        orig_array = np.array(original_img, dtype=np.float32) / 255.0
        comp_array = np.array(compressed_img, dtype=np.float32) / 255.0
        ssim_value = ssim(orig_array, comp_array, channel_axis=2, data_range=1.0)

        return {"ssim": float(ssim_value)}
    except Exception as e:
        print(f"Error calculating metrics: {e}")
        return {"ssim": 0.99}


def compress_audio(audio_bytes, bitrate="128k"):
    try:
        buffer = BytesIO(audio_bytes)
        with wave.open(buffer, 'rb') as wav_file:
            n_channels = wav_file.getnchannels()
            sample_width = wav_file.getsampwidth()
            frame_rate = wav_file.getframerate()
            n_frames = wav_file.getnframes()
            audio_data = wav_file.readframes(n_frames)
        
        audio_array = np.frombuffer(audio_data, dtype=np.int16)
        if n_channels > 1:
            audio_array = audio_array.reshape(-1, n_channels)
        
        downsample_factor = 2
        compressed_audio = signal.decimate(audio_array, downsample_factor, axis=0)
        compressed_audio = compressed_audio.astype(np.int16)
        
        output = BytesIO()
        with wave.open(output, 'wb') as wav_file:
            wav_file.setnchannels(n_channels)
            wav_file.setsampwidth(sample_width)
            wav_file.setframerate(frame_rate // downsample_factor)
            wav_file.writeframes(compressed_audio.tobytes())
        
        output.seek(0)
        return output.getvalue()
    except Exception as e:
        print(f"Error compressing audio: {e}")
        return audio_bytes


def calculate_audio_loss(original_bytes, compressed_bytes):
    try:
        orig_buffer = BytesIO(original_bytes)
        comp_buffer = BytesIO(compressed_bytes)
        
        with wave.open(orig_buffer, 'rb') as wav_file:
            orig_frame_rate = wav_file.getframerate()
            orig_n_frames = wav_file.getnframes()
            orig_audio = wav_file.readframes(orig_n_frames)
        
        with wave.open(comp_buffer, 'rb') as wav_file:
            comp_frame_rate = wav_file.getframerate()
            comp_n_frames = wav_file.getnframes()
            comp_audio = wav_file.readframes(comp_n_frames)
        
        orig_array = np.frombuffer(orig_audio, dtype=np.int16).astype(np.float32)
        comp_array = np.frombuffer(comp_audio, dtype=np.int16).astype(np.float32)
        
        if orig_frame_rate != comp_frame_rate:
            ratio = orig_frame_rate / comp_frame_rate
            if len(comp_array) < len(orig_array):
                comp_array = np.repeat(comp_array, int(ratio))[:len(orig_array)]
        
        if len(orig_array) != len(comp_array):
            min_len = min(len(orig_array), len(comp_array))
            orig_array = orig_array[:min_len]
            comp_array = comp_array[:min_len]
        
        mse = np.mean((orig_array - comp_array) ** 2)
        if mse == 0:
            snr = 100.0
        else:
            signal_power = np.mean(orig_array ** 2)
            snr = 10 * np.log10(signal_power / mse) if signal_power > 0 else 100.0
        
        return {"snr": float(snr)}
    except Exception as e:
        print(f"Error calculating audio metrics: {e}")
        return {"snr": 40.0}


def save_audio(audio_bytes, message_id):
    try:
        os.makedirs(IMAGES_DIR, exist_ok=True)

        original_path = os.path.join(IMAGES_DIR, f"audio_{message_id}_original.wav")
        with open(original_path, "wb") as f:
            f.write(audio_bytes)

        compressed = compress_audio(audio_bytes, bitrate="128k")
        compressed_path = os.path.join(IMAGES_DIR, f"audio_{message_id}_compressed.wav")
        with open(compressed_path, "wb") as f:
            f.write(compressed)

        metrics = calculate_audio_loss(audio_bytes, compressed)

        compression_ratio = (1 - len(compressed) / len(audio_bytes)) * 100

        print(
            f"Audio saved: {compressed_path} (original: {len(audio_bytes)} bytes -> compressed: {len(compressed)} bytes)"
        )
        print(f"  Compression ratio: {compression_ratio:.1f}%")
        print(f"  Audio quality metrics: SNR={metrics['snr']:.2f}dB")

        return {
            "id": message_id,
            "snr": float(round(metrics["snr"], 2)),
            "compression_ratio": float(round(compression_ratio, 1)),
            "original_size": int(len(audio_bytes)),
            "compressed_size": int(len(compressed)),
        }
    except Exception as e:
        print(f"Error saving audio: {e}")
        return None


HTML = """<!doctype html>
<html>
<head>
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>LAN Chat</title>
  <style>
    body { font-family: sans-serif; max-width: 680px; margin: 0 auto; padding: 12px; }
    #log { border: 1px solid #ccc; border-radius: 8px; height: 50vh; overflow: auto; padding: 8px; }
    .msg { margin: 8px 0; padding: 8px; background: #f5f5f5; border-radius: 4px; }
    .msg-text { font-weight: bold; }
    .msg-img { max-width: 100%; max-height: 250px; margin-top: 6px; border-radius: 4px; }
    .img-container { margin-top: 6px; }
    .download-btn { background: #4CAF50; color: white; border: none; padding: 6px 10px; border-radius: 4px; cursor: pointer; font-size: 13px; margin-right: 6px; }
    .download-btn:hover { background: #45a049; }
    .metrics { font-size: 12px; color: #666; margin-top: 8px; padding: 8px; background: #fff; border-left: 3px solid #4CAF50; border-radius: 4px; }
    .metrics-item { margin: 3px 0; }
    .row { margin: 6px 0; }
    input, button { font-size: 16px; padding: 8px; }
    #name { width: 35%; }
    #msg { width: 45%; }
    #file { padding: 6px; }
  </style>
</head>
<body>
  <h3>LAN Chat</h3>
  <div class="row"><input id="name" placeholder="name" /></div>
  <div id="log"></div>
  <div class="row">
    <input id="msg" placeholder="message" />
    <input id="file" type="file" accept="image/*" />
    <input id="audio" type="file" accept="audio/*" />
    <button onclick="sendMsg()">Send</button>
  </div>
  <script>
    let after = 0;
    const log = document.getElementById('log');
    const nameEl = document.getElementById('name');
    const msgEl = document.getElementById('msg');
    const fileEl = document.getElementById('file');
    const audioEl = document.getElementById('audio');

    function addMessage(m) {
      const div = document.createElement('div');
      div.className = 'msg';
      const textDiv = document.createElement('div');
      textDiv.className = 'msg-text';
      textDiv.textContent = m.name + ': ' + m.text;
      div.appendChild(textDiv);
      
      if (m.image_id) {
        const imgContainer = document.createElement('div');
        imgContainer.className = 'img-container';
        
        const img = document.createElement('img');
        img.className = 'msg-img';
        img.src = '/image/' + m.image_id;
        imgContainer.appendChild(img);
        
        const btnContainer = document.createElement('div');
        btnContainer.style.marginTop = '6px';
        
        const downloadOriginal = document.createElement('button');
        downloadOriginal.className = 'download-btn';
        downloadOriginal.textContent = 'Download Original';
        downloadOriginal.onclick = () => {
          const a = document.createElement('a');
          a.href = '/image-original/' + m.image_id;
          a.download = 'image_' + m.image_id + '_original.png';
          a.click();
        };
        btnContainer.appendChild(downloadOriginal);
        
        const downloadCompressed = document.createElement('button');
        downloadCompressed.className = 'download-btn';
        downloadCompressed.textContent = 'Download Compressed';
        downloadCompressed.onclick = () => {
          const a = document.createElement('a');
          a.href = '/image/' + m.image_id;
          a.download = 'image_' + m.image_id + '.jpg';
          a.click();
        };
        btnContainer.appendChild(downloadCompressed);
        
        imgContainer.appendChild(btnContainer);
        
        if (m.metrics) {
          const metrics = document.createElement('div');
          metrics.className = 'metrics';
          metrics.innerHTML = `
            <div class="metrics-item"><strong>Quality Analysis:</strong></div>
            <div class="metrics-item">📊 Compression: ${m.metrics.compression_ratio}% (${m.metrics.original_size} → ${m.metrics.compressed_size} bytes)</div>
            <div class="metrics-item">🎯 Accuracy (SSIM): ${(100 - m.metrics.visual_loss).toFixed(2)}%</div>
            <div class="metrics-item">📉 Visual Loss: ${m.metrics.visual_loss}%</div>
          `;
          imgContainer.appendChild(metrics);
        }
        
        div.appendChild(imgContainer);
      }
      
      if (m.audio_id) {
        const audioContainer = document.createElement('div');
        audioContainer.className = 'audio-container';
        audioContainer.style.marginTop = '6px';
        
        const audio = document.createElement('audio');
        audio.className = 'msg-audio';
        audio.src = '/audio/' + m.audio_id;
        audio.controls = true;
        audio.style.width = '100%';
        audio.style.marginBottom = '6px';
        audioContainer.appendChild(audio);
        
        const btnContainer = document.createElement('div');
        btnContainer.style.marginTop = '6px';
        
        const downloadOriginal = document.createElement('button');
        downloadOriginal.className = 'download-btn';
        downloadOriginal.textContent = 'Download Original';
        downloadOriginal.onclick = () => {
          const a = document.createElement('a');
          a.href = '/audio-original/' + m.audio_id;
          a.download = 'audio_' + m.audio_id + '_original.wav';
          a.click();
        };
        btnContainer.appendChild(downloadOriginal);
        
        const downloadCompressed = document.createElement('button');
        downloadCompressed.className = 'download-btn';
        downloadCompressed.textContent = 'Download Compressed';
        downloadCompressed.onclick = () => {
          const a = document.createElement('a');
          a.href = '/audio/' + m.audio_id;
          a.download = 'audio_' + m.audio_id + '.mp3';
          a.click();
        };
        btnContainer.appendChild(downloadCompressed);
        
        audioContainer.appendChild(btnContainer);
        
        if (m.audio_metrics) {
          const metrics = document.createElement('div');
          metrics.className = 'metrics';
          metrics.innerHTML = `
            <div class="metrics-item"><strong>Audio Quality Analysis:</strong></div>
            <div class="metrics-item">📊 Compression: ${m.audio_metrics.compression_ratio}% (${m.audio_metrics.original_size} → ${m.audio_metrics.compressed_size} bytes)</div>
            <div class="metrics-item">🎵 Quality (SNR): ${m.audio_metrics.snr} dB</div>
          `;
          audioContainer.appendChild(metrics);
        }
        
        div.appendChild(audioContainer);
      }
      
      log.appendChild(div);
      log.scrollTop = log.scrollHeight;
    }

    async function poll() {
      try {
        const r = await fetch('/messages?after=' + after);
        const data = await r.json();
        for (const m of data.messages) {
          addMessage(m);
          after = m.id;
        }
      } catch (_) {}
      setTimeout(poll, 700);
    }

    async function sendMsg() {
      const name = nameEl.value.trim() || 'Anonymous';
      const text = msgEl.value.trim();
      const file = fileEl.files[0];
      const audio = audioEl.files[0];
      
      if (!text && !file && !audio) return;
      
      if (file) {
        const formData = new FormData();
        formData.append('name', name);
        formData.append('text', text || '(image)');
        formData.append('file', file);
        await fetch('/upload', {
          method: 'POST',
          body: formData
        });
      } else if (audio) {
        const formData = new FormData();
        formData.append('name', name);
        formData.append('text', text || '(audio)');
        formData.append('audio', audio);
        await fetch('/upload-audio', {
          method: 'POST',
          body: formData
        });
      } else {
        await fetch('/send', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name, text })
        });
      }
      msgEl.value = '';
      fileEl.value = '';
      audioEl.value = '';
    }

    msgEl.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') sendMsg();
    });

    poll();
  </script>
</body>
</html>
"""


def get_lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


class ChatHandler(BaseHTTPRequestHandler):
    def json_response(self, payload, status=200):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            data = HTML.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if parsed.path == "/messages":
            q = parse_qs(parsed.query)
            after = int(q.get("after", ["0"])[0])
            self.json_response({"messages": [m for m in messages if m["id"] > after]})
            return

        if parsed.path.startswith("/image/"):
            image_id = parsed.path.split("/")[-1]
            try:
                image_path = os.path.join(IMAGES_DIR, f"img_{image_id}.jpg")
                with open(image_path, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.send_header(
                    "Content-Disposition",
                    f'attachment; filename="image_{image_id}.jpg"',
                )
                self.end_headers()
                self.wfile.write(data)
                return
            except:
                self.send_error(404)
                return

        if parsed.path.startswith("/image-original/"):
            image_id = parsed.path.split("/")[-1]
            try:
                image_path = os.path.join(IMAGES_DIR, f"img_{image_id}_original.png")
                with open(image_path, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(data)))
                self.send_header(
                    "Content-Disposition",
                    f'attachment; filename="image_{image_id}_original.png"',
                )
                self.end_headers()
                self.wfile.write(data)
                return
            except:
                self.send_error(404)
                return

        if parsed.path.startswith("/audio/"):
            audio_id = parsed.path.split("/")[-1]
            try:
                audio_path = os.path.join(IMAGES_DIR, f"audio_{audio_id}_compressed.wav")
                with open(audio_path, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(data)))
                self.send_header(
                    "Content-Disposition",
                    f'attachment; filename="audio_{audio_id}_compressed.wav"',
                )
                self.end_headers()
                self.wfile.write(data)
                return
            except:
                self.send_error(404)
                return

        if parsed.path.startswith("/audio-original/"):
            audio_id = parsed.path.split("/")[-1]
            try:
                audio_path = os.path.join(IMAGES_DIR, f"audio_{audio_id}_original.wav")
                with open(audio_path, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(data)))
                self.send_header(
                    "Content-Disposition",
                    f'attachment; filename="audio_{audio_id}_original.wav"',
                )
                self.end_headers()
                self.wfile.write(data)
                return
            except:
                self.send_error(404)
                return

    def do_POST(self):
        global next_id

        if self.path == "/upload":
            content_type = self.headers.get("Content-Type", "")
            if "multipart/form-data" not in content_type:
                self.json_response({"ok": False}, 400)
                return

            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)

                boundary = content_type.split("boundary=")[1].encode()
                parts = body.split(b"--" + boundary)

                name = "Anonymous"
                text = ""
                image_data = None

                for part in parts:
                    if b"Content-Disposition" not in part:
                        continue

                    if b'name="name"' in part:
                        name = (
                            part.split(b"\r\n\r\n")[1]
                            .split(b"\r\n")[0]
                            .decode()
                            .strip()[:30]
                        )
                    elif b'name="text"' in part:
                        text = (
                            part.split(b"\r\n\r\n")[1]
                            .split(b"\r\n")[0]
                            .decode()
                            .strip()[:300]
                        )
                    elif b'name="file"' in part:
                        file_data = part.split(b"\r\n\r\n", 1)[1]
                        image_data = file_data.rsplit(b"\r\n", 1)[0]

                if not image_data:
                    self.json_response({"ok": False}, 400)
                    return

                name = name or "Anonymous"
                text = text or "(image)"

                msg = {"id": next_id, "name": name, "text": text}
                metrics_data = save_image(image_data, next_id)

                if metrics_data:
                    msg["image_id"] = metrics_data["id"]
                    msg["metrics"] = {
                        "compression_ratio": metrics_data["compression_ratio"],
                        "visual_loss": metrics_data["visual_loss"],
                        "ssim": metrics_data["ssim"],
                        "original_size": metrics_data["original_size"],
                        "compressed_size": metrics_data["compressed_size"],
                    }
                    messages.append(msg)
                    next_id += 1
                    save_messages_to_file()
                    print(f"[{msg['id']}] {name}: {text} (image uploaded)")
                    self.json_response({"ok": True})
                else:
                    self.json_response({"ok": False}, 500)
            except Exception as e:
                print(f"Error uploading image: {e}")
                self.json_response({"ok": False}, 500)
            return

        if self.path == "/upload-audio":
            content_type = self.headers.get("Content-Type", "")
            if "multipart/form-data" not in content_type:
                self.json_response({"ok": False}, 400)
                return

            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length)

                boundary = content_type.split("boundary=")[1].encode()
                parts = body.split(b"--" + boundary)

                name = "Anonymous"
                text = ""
                audio_data = None

                for part in parts:
                    if b"Content-Disposition" not in part:
                        continue

                    if b'name="name"' in part:
                        name = (
                            part.split(b"\r\n\r\n")[1]
                            .split(b"\r\n")[0]
                            .decode()
                            .strip()[:30]
                        )
                    elif b'name="text"' in part:
                        text = (
                            part.split(b"\r\n\r\n")[1]
                            .split(b"\r\n")[0]
                            .decode()
                            .strip()[:300]
                        )
                    elif b'name="audio"' in part:
                        file_data = part.split(b"\r\n\r\n", 1)[1]
                        audio_data = file_data.rsplit(b"\r\n", 1)[0]

                if not audio_data:
                    self.json_response({"ok": False}, 400)
                    return

                name = name or "Anonymous"
                text = text or "(audio)"

                msg = {"id": next_id, "name": name, "text": text}
                metrics_data = save_audio(audio_data, next_id)

                if metrics_data:
                    msg["audio_id"] = metrics_data["id"]
                    msg["audio_metrics"] = {
                        "compression_ratio": metrics_data["compression_ratio"],
                        "snr": metrics_data["snr"],
                        "original_size": metrics_data["original_size"],
                        "compressed_size": metrics_data["compressed_size"],
                    }
                    messages.append(msg)
                    next_id += 1
                    save_messages_to_file()
                    print(f"[{msg['id']}] {name}: {text} (audio uploaded)")
                    self.json_response({"ok": True})
                else:
                    self.json_response({"ok": False}, 500)
            except Exception as e:
                print(f"Error uploading audio: {e}")
                self.json_response({"ok": False}, 500)
            return

        if self.path != "/send":
            self.send_error(404)
            return

        length = int(self.headers.get("Content-Length", "0"))
        try:
            payload = json.loads(self.rfile.read(length).decode())
        except json.JSONDecodeError:
            self.json_response({"ok": False}, 400)
            return

        name = (payload.get("name") or "Anonymous").strip()[:30]
        text = (payload.get("text") or "").strip()[:300]
        if not text:
            self.json_response({"ok": False}, 400)
            return

        save_message(name, text)

        bot_responses = {
            "what is your gender": "i dont have any gender, i am a machine",
            "what are you": "I am a AI Bot",
            "do you like coding": "Yes",
        }

        for trigger, response in bot_responses.items():
            if text.lower() == trigger:
                save_message("Bot", response)
                break

        if len(messages) > 200:
            del messages[:100]
        self.json_response({"ok": True})


def main():
    load_messages_from_file()
    server = HTTPServer((HOST, PORT), ChatHandler)
    print(f"\nWebsite chat running on http://{HOST}:{PORT}")
    print(f"Open on phone: http://{get_lan_ip()}:{PORT}\n")
    server.serve_forever()


if __name__ == "__main__":
    main()

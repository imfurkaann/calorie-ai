#!/usr/bin/env python3
import time
import httpx
from PIL import Image
import io
import sys

if sys.platform.startswith("win"):
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass

def generate_test_jpeg():
    # Generate a simple 400x300 red JPEG image (exceeds 1KB threshold)
    img = Image.new("RGB", (400, 300), color=(250, 100, 100))
    img_bytes = io.BytesIO()
    img.save(img_bytes, format="JPEG")
    return img_bytes.getvalue()

def test_upload():
    print("Generating test image...")
    image_data = generate_test_jpeg()
    
    print("Sending POST request to http://127.0.0.1:8000/api/v1/analyze...")
    files = {"image": ("test_food.jpg", image_data, "image/jpeg")}
    data = {"language": "tr", "meal_context": "ara öğün"}
    
    try:
        r = httpx.post("http://127.0.0.1:8000/api/v1/analyze", data=data, files=files, timeout=30.0)
        print(f"Status Code: {r.status_code}")
        response_json = r.json()
        print(f"Response: {response_json}")
        
        if r.status_code == 202:
            task_id = response_json["task_id"]
            print(f"Polling task {task_id} status...")
            for _ in range(10):
                time.sleep(2)
                poll_r = httpx.get(f"http://127.0.0.1:8000/api/v1/analyze/{task_id}")
                poll_json = poll_r.json()
                print(f"Current Status: {poll_json.get('status')}...")
                if poll_json.get("status") == "completed":
                    print("Success! Nutrition results:")
                    print(poll_json.get("result"))
                    break
                elif poll_json.get("status") == "failed":
                    print("Task Failed!")
                    print(poll_json.get("error"))
                    break
    except Exception as e:
        print(f"HTTP request failed: {e}")

if __name__ == "__main__":
    test_upload()

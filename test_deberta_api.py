"""
Script kiểm thử nhanh (Smoke Test) & đo độ trễ API DeBERTa-v3
Chạy sau khi khởi động server: python deberta_api.py
"""
import requests
import json

API_URL = "http://localhost:8001/api/v1/evaluate-essay"

sample_essay = """
In modern society, whether high school students should wear uniforms remains a controversial issue.
Some people argue that uniforms restrict personal expression and creativity among young learners.
However, I firmly believe that mandatory school uniforms bring significant benefits to the educational environment.
First of all, wearing identical outfits reduces economic inequality and prevents peer pressure related to expensive fashion brands.
Consequently, students can focus more effectively on their academic studies rather than their outward appearance.
Furthermore, uniforms foster a strong sense of belonging and discipline within the school community.
In conclusion, although freedom of choice is important, implementing school uniforms creates a fairer and more focused learning atmosphere.
"""

payload = {
    "user_id": 2,
    "prompt_id": 1,
    "essay_text": sample_essay,
}

resp = requests.post(API_URL, json=payload, timeout=30)
print("HTTP Status:", resp.status_code)
print(json.dumps(resp.json(), indent=2, ensure_ascii=False))

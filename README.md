# 🥗 CaloriAI — AI-Powered Food Calorie Tracker

> **Binlerce kullanıcıya hizmet verebilecek, production-grade AI kalori hesaplama backend API sistemi.**

---

## ✨ Özellikler

- 🤖 **Hybrid AI Pipeline** — GPT-4o (birincil) + Gemini 1.5 Pro (otomatik fallback)
- 🇹🇷 **Türkçe Yemek Desteği** — Köfte, döner, pide, lahmacun ve daha fazlası
- 📊 **USDA FDC Doğrulaması** — Bilimsel olarak doğrulanmış besin değerleri
- 🔒 **Güvenlik** — EXIF silme, magic bytes doğrulama, rate limiting
- ⚡ **Asenkron** — Celery + Redis task queue (binlerce eşzamanlı istek)
- 📈 **Güven Aralığı** — Tahmin belirsizliğini dürüstçe bildirme
- 💰 **Maliyet Optimizasyonu** — Akıllı model routing (%60 maliyet azalma)

---

## 🏗️ Mimari

```
Website → FastAPI → Redis Queue → Celery Worker → GPT-4o + USDA → PostgreSQL
                                                       ↓ (fallback)
                                                   Gemini 1.5 Pro
```

---

## 🚀 Kurulum

### 1. Gereksinimleri Kur

```powershell
# Python 3.11+ gereklidir
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

### 2. Environment Dosyasını Oluştur

```powershell
copy .env.example .env
```

Ardından `.env` dosyasını aç ve şu değerleri doldur:

```ini
OPENAI_API_KEY=sk-...          # OpenAI API key (zorunlu)
GEMINI_API_KEY=AIza...         # Google Gemini API key (fallback için)
USDA_API_KEY=...               # https://fdc.nal.usda.gov/ adresinden ücretsiz al
SECRET_KEY=...                 # 32+ karakter rastgele string
JWT_SECRET_KEY=...             # 32+ karakter rastgele string
POSTGRES_PASSWORD=...          # Güçlü bir şifre seç
```

### 3. Veritabanı ve Redis Başlat

```powershell
docker-compose up -d
```

Bu komut şu servisleri başlatır:
- **PostgreSQL** (port 5432)
- **Redis** (port 6379)
- **Flower** (Celery monitor, port 5555)

### 4. Veritabanı Migration

```powershell
.venv\Scripts\alembic upgrade head
```

### 5. API Sunucusunu Başlat

```powershell
.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

### 6. Celery Worker Başlat (Yeni Terminalde)

```powershell
.venv\Scripts\celery -A app.tasks.celery_app worker -l info -c 4
```

---

## 📡 API Kullanımı

### Görsel Analiz Gönder

```bash
curl -X POST http://localhost:8000/api/v1/analyze \
  -H "X-API-Key: cai_your_api_key" \
  -F "image=@yemek.jpg" \
  -F "language=tr" \
  -F "meal_context=öğle"
```

**Yanıt:**
```json
{
  "task_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "pending",
  "estimated_completion_seconds": 5,
  "poll_url": "/api/v1/analyze/550e8400-..."
}
```

### Sonucu Sorgula

```bash
curl http://localhost:8000/api/v1/analyze/550e8400-... \
  -H "X-API-Key: cai_your_api_key"
```

**Tamamlandığında:**
```json
{
  "task_id": "550e8400-...",
  "status": "completed",
  "result": {
    "detected_foods": [
      {
        "food_name": "Izgara Köfte",
        "estimated_weight_g": 160.0,
        "portion_description": "4 adet orta boy köfte",
        "confidence": 0.92,
        "usda_verified": true,
        "nutrition": {
          "calories_kcal": 342.0,
          "protein_g": 28.5,
          "carbs_g": 4.2,
          "fat_g": 22.8
        }
      }
    ],
    "total_nutrition": {
      "calories_kcal": 342.0,
      "protein_g": 28.5,
      "carbs_g": 4.2,
      "fat_g": 22.8
    },
    "confidence_interval": {
      "min_calories": 308.0,
      "max_calories": 376.0,
      "overall_confidence": 0.89,
      "confidence_label": "Yüksek"
    },
    "model_used": "gpt-4o",
    "processing_time_ms": 3241
  }
}
```

---

## 🧪 Testler

```powershell
# Unit testler
.venv\Scripts\pytest tests/unit/ -v

# Integration testler
.venv\Scripts\pytest tests/integration/ -v

# Tüm testler + coverage
.venv\Scripts\pytest --cov=app --cov-report=html
```

---

## 📊 Monitoring

| Servis | URL |
|--------|-----|
| **API Docs** | http://localhost:8000/docs |
| **ReDoc** | http://localhost:8000/redoc |
| **Health Check** | http://localhost:8000/api/v1/health |
| **Flower (Celery)** | http://localhost:5555 |

---

## 📁 Proje Yapısı

```
calori_tracker_ai/
├── app/
│   ├── core/           # Config, logging, security, exceptions
│   ├── api/v1/         # FastAPI endpoints + dependencies
│   ├── services/
│   │   ├── ai/         # LiteLLM, GPT-4o, model routing, prompts
│   │   ├── image/      # Image validation, EXIF strip, hashing
│   │   └── nutrition/  # USDA client, calorie calculator
│   ├── tasks/          # Celery tasks
│   ├── db/             # SQLAlchemy models
│   └── schemas/        # Pydantic schemas
├── migrations/         # Alembic migrations
├── tests/              # Unit + integration tests
├── scripts/            # Utility scripts
├── docker-compose.yml  # Local dev services
├── .env.example        # Environment template
└── requirements.txt    # Dependencies
```

---

## 🔐 Güvenlik Notları

- `.env` dosyası **asla** version control'e eklenmemelidir
- API key'ler sadece **hash** olarak saklanır (raw key = tek seferlik gösterim)
- Tüm görseller işlendikten sonra **silinir** (GDPR uyumu)
- EXIF metadata **otomatik silinir** (GPS, cihaz bilgisi koruması)
- Rate limiting API key başına aktiftir

---

## 📄 Lisans

Özel / Proprietary — Tüm hakları saklıdır.

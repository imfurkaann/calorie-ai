# CaloriAI — Google Cloud Run Deploy Rehberi

Bu repo Cloud Run'da **ücretsiz katmanda** çalışacak şekilde hazırlandı.
Eklenen dosyalar: `Dockerfile`, `.dockerignore`, `.env.cloudrun.example`.

Önemli tespit: canlı kod **tamamen stateless** — sadece
`POST /api/v1/analyze` + `GET /api/v1/health` servis ediliyor; DB, Redis ve
Celery aktif kod yolunda kullanılmıyor (`app/main.py` başlığı da bunu söylüyor).
Yani ne Postgres ne Redis kurmaya gerek var; tek dış bağımlılık OpenAI API.

---

## 0. Ön hazırlık (bir kere)

1. **GCP hesabı/projesi:** hotel-ai ile aynı GCP projesini kullanabilirsin
   (ayrı proje açmaya gerek yok, kota proje bazlı sıkışmaz).
2. **Bu repo GitHub'da olmalı.**

## 1. Cloud Run servisini oluştur (push → otomatik deploy dahil)

Console → **Cloud Run → Create Service**:

1. **"Continuously deploy from a repository"** seç → *Set up with Cloud Build*
   → GitHub'ı bağla → bu repoyu seç → branch: `^master$` (bu reponun
   varsayılan dalı `main` değil `master`)
   → Build type: **Dockerfile** (yolu: `/Dockerfile`).
2. **Region:** `europe-west1` (hotel-ai ile aynı bölge).
3. **Authentication:** *Allow unauthenticated invocations*.
4. **Container** sekmesi:
   - Memory: **512 MiB**, CPU: **1**
   - Request timeout: **120** saniye (görsel analizi ~10-30 sn sürüyor)
   - Min instances: **0**, Max instances: **2**
5. **Variables & Secrets:** `.env.cloudrun.example` içindekileri gir.
   Dikkat: config sınıfı `SECRET_KEY`, `JWT_SECRET_KEY`, `POSTGRES_PASSWORD`
   ve `DATABASE_URL`'i zorunlu tutuyor ama kod bunları kullanmıyor —
   örnekteki dummy değerler yeterli. `OPENAI_API_KEY`'i Secret Manager
   referansı olarak ekle.
6. **Create** → ilk build ~5-8 dk (litellm bağımlılıkları büyük). Bittiğinde
   `https://calorie-ai-xxxx-ew.a.run.app` gibi bir URL alırsın.

> Bu adım Cloud Build trigger'ı da kurar: `master`'a her push otomatik deploy
> olur. Rollback: Cloud Run → Revisions → eski revizyona "Manage traffic".

## 2. Vercel tarafını bağla

`CALORIE_API_URL` **tam endpoint** bekliyor (taban URL değil):

```
CALORIE_API_URL=https://calorie-ai-xxxx-ew.a.run.app/api/v1/analyze
```

## Doğrulama

```bash
curl https://calorie-ai-xxxx-ew.a.run.app/api/v1/health

curl -X POST https://calorie-ai-xxxx-ew.a.run.app/api/v1/analyze \
  -F "image=@test_yemek.jpg"
```

## Bilinen sınırlar

- **Soğuk başlangıç:** boşta kalınca container kapanır, sonraki ilk istek
  2-8 sn gecikir (litellm import'u nedeniyle hotel-ai'den biraz daha uzun
  olabilir). Sorun olursa `min-instances=1` (aylık ~5-10$).
- Rate limiting env'leri var ama canlı kodda Redis'siz sınırlı; kötüye
  kullanım endişesi olursa Cloud Armor / API key eklenebilir.

## Alternatif: gcloud CLI ile tek seferlik manuel deploy

```bash
gcloud run deploy calorie-ai --source . --region europe-west1 \
  --allow-unauthenticated --memory 512Mi --timeout 120
```

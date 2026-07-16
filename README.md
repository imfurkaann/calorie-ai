# CaloriAI

Görsellerden yiyecekleri tanıyan, porsiyonu aralık olarak tahmin eden ve besin değerlerini USDA FoodData Central ile eşleştiren FastAPI servisi.

> Tek bir fotoğraf gerçek ağırlığı doğrudan ölçemez. Bu servis tüketiciye yardımcı tahmin üretir; tıbbi, klinik veya hassas diyet ölçümü değildir.

## Güncel çalışma biçimi

```
Görsel
  → güvenli doğrulama, EXIF yön düzeltme, 1536 px yeniden boyutlandırma
  → düşük maliyetli ilk analiz: gpt-5.4-mini
  → belirsiz/karmaşık ise gpt-5.6-terra
  → güçlü isim + pişirme durumu eşleşmesi varsa USDA FDC
  → merkezi kalori + gerçekçi alt/üst aralık + kaynak bilgisi
```

Desteklenen giriş türleri: tabak yemeği, içecek, ambalaj, besin etiketi, menü/fiş, tarif, tek malzeme, yemek olmayan veya belirsiz görseller.

Uygulama şu anda isteğe aynı bağlantıda yanıt veren sade bir API'dir. Veritabanı, Celery kuyruğu, kullanıcı doğrulama ve rate limit çalışma akışına bağlı değildir; üretim ölçeğinde ayrıca eklenmelidir.

## Neden iki model?

Her istekte güçlü modeli kullanmak maliyeti gereksiz artırır. İlk geçiş düşük maliyetli modelle yapılır. Aşağıdaki durumlarda güçlü modele otomatik yükseltilir:

- sahne veya yiyecek kimliği düşük güvenliyse
- porsiyon güveni düşükse
- tabak/malzeme görselinde ağırlık üretilemiyorsa
- dört veya daha fazla ayrı öğe varsa

Piksel bilgisi yetersiz kötü bir fotoğraf ikinci modele gönderilmez; kullanıcıdan daha iyi görsel istenir. Eşikler `.env` üzerinden değiştirilebilir.

Kullanılan fiyat anlık görüntüsü ve model seçimi [OpenAI model belgelerine](https://developers.openai.com/api/docs/models) dayanır. Uygulama her yanıtta token sayılarını ve ayarlanabilir fiyatlarla `estimated_ai_cost_usd` değerini döndürür. Fiyatlar değiştiğinde `.env` değerleri güncellenmelidir.

## Kurulum

Python 3.13/Windows için doğrulanmıştır.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
```

`.env` içinde en az şunları ayarlayın:

```ini
OPENAI_API_KEY=...
USDA_API_KEY=...
SECRET_KEY=32-karakterden-uzun-bir-değer
JWT_SECRET_KEY=32-karakterden-uzun-bir-değer
```

Gemini yedeği isteniyorsa `GEMINI_API_KEY` ekleyin. Boş bırakılırsa yedek sağlayıcı çağrılmaz.

## Çalıştırma

```powershell
.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

- API belgesi: http://127.0.0.1:8000/docs
- Sağlık: http://127.0.0.1:8000/api/v1/health
- Yerel demo: http://127.0.0.1:8000/demo

## Kullanım

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/analyze ^
  -F "image=@yemek.jpg" ^
  -F "language=tr" ^
  -F "meal_context=Tabağın tamamı tüketildi; kase 400 ml"
```

`meal_context` isteğe bağlıdır. Bilinen kap hacmi, paket gramı, tüketilen oran veya tarif bilgisi porsiyon doğruluğunu belirgin biçimde artırır.

Yanıtta önemli alanlar:

- `estimated_weight_g/min/max`: merkezi porsiyon ve aralığı
- `identification_confidence`, `portion_confidence`: ayrı kalite sinyalleri
- `nutrition_source`: `usda_fdc`, `ai_estimate` veya `unavailable`
- `source_description`, `source_match_score`: veri tabanı eşleşmesi
- `calories_kcal/min/max`: öğe kalorisi ve aralığı
- `needs_user_input`, `clarifying_questions`: güvenilir sonuç için gereken bilgi
- `model_escalated`, tokenlar, gecikme ve tahmini AI maliyeti

`confidence_interval.is_statistically_calibrated=false` özellikle korunur: döndürülen aralık deneysel olarak kalibre edilmiş istatistiksel güven aralığı değildir.

## Test ve başarı ölçümü

```powershell
.venv\Scripts\python -m pytest -q -p no:cacheprovider
```

Gerçek doğruluğu ölçmek için [değerlendirme yönergesini](evals/README.md) kullanın:

```powershell
.venv\Scripts\python scripts\evaluate.py evals\manifest.jsonl --output eval-results.json
```

Sentetik renkli şekiller veya birkaç rastgele internet fotoğrafı başarı kanıtı değildir. Model/prompt kararı; tartılmış, tarif bilgisi bilinen, geliştirme setinden ayrı gerçek bir test setinin MAE/MAPE, tanıma, aralık kapsama, gecikme ve maliyet sonuçlarına göre verilmelidir.

## Güvenlik ve üretim notları

- Görseller bellekte işlenir, kalıcı olarak kaydedilmez.
- Gerçek dosya imzası kontrol edilir; EXIF/GPS temizlenir ve telefon yönü korunur.
- Sıkıştırma bombalarına karşı piksel sınırı vardır.
- `.env` ve API anahtarları git'e eklenmemelidir.
- Genel internete açmadan önce kimlik doğrulama, rate limit, istek kotası, merkezi önbellek, gözlemleme ve kötüye kullanım denetimi eklenmelidir.
- Kullanıcıya sağlık tanısı veya kesin günlük enerji ihtiyacı verilmemelidir. Günlük yüzde yalnızca açıkça sağlanan kalori hedefiyle hesaplanır.

Detaylı inceleme ve karar gerekçeleri: [TECHNICAL_REVIEW.md](TECHNICAL_REVIEW.md).

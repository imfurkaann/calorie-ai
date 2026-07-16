# CaloriAI değerlendirme seti

Başarı, birkaç seçilmiş fotoğrafla değil; tartılmış ve kalorisi güvenilir biçimde hesaplanmış bağımsız bir test setiyle ölçülmelidir.

## Önerilen veri toplama

İlk karar için en az 100, model seçimi için tercihen 300+ örnek toplayın. Aynı fotoğrafı hem prompt/model ayarında hem son testte kullanmayın.

Dağılımı dengeli tutun:

- Türk ve uluslararası tabak yemekleri
- çorba, pilav, makarna, salata, kızartma, soslu ve karışık yemekler
- içecekler, tatlılar ve küçük atıştırmalar
- ambalaj önü, besin etiketi, menü/fiş, tarif ve tek malzeme görselleri
- iyi/kötü ışık, üstten/eğik açı, kısmi kapanma
- küçük/orta/büyük porsiyonlar
- yemek olmayan ve analiz edilemeyecek görseller

Her tabak için mümkünse mutfak terazisiyle ayrı bileşen gramları, tarifte kullanılan yağ/sos ve güvenilir besin verisi kaydedilmelidir. İnsan etiketleyici, model sonucunu görmeden gerçeği yazmalıdır.

## Manifest

Her satır bir JSON nesnesidir. Örnek: [manifest.example.jsonl](manifest.example.jsonl).

Zorunlu alanlar: `image`, `ground_truth.total_calories_kcal`. Ağırlık ve yiyecek listesi eklenirse porsiyon ve tanıma metrikleri de hesaplanır.

## Çalıştırma

Önce API'yi başlatın:

```powershell
.venv\Scripts\uvicorn app.main:app --port 8000
```

Sonra:

```powershell
.venv\Scripts\python scripts\evaluate.py evals\manifest.jsonl --output eval-results.json
```

Rapor kalori MAE/MAPE, ağırlık MAE/MAPE, gerçek kalorinin döndürülen aralık içinde kalma oranı, yiyecek geri çağırma, p50/p95 gecikme, pahalı modele yükseltme oranı ve tahmini AI maliyetini içerir.

## Kabul kapısı önerisi

Üretim hedefi veriyle netleştirilmelidir. Başlangıç kapısı olarak:

- yemek tanıma recall ≥ %90
- kalori MAPE ≤ %25 tüketici kullanımında iyi bir hedef; tek fotoğraf için zorlayıcıdır
- aralık kapsama ≥ %80
- başarısız yanıt < %1
- p95 gecikme ve ortalama maliyet ürün bütçesine uygun
- düşük ve yüksek kaloriyi sistematik eksik tahmin etmeme

Bu eşikler klinik doğruluk anlamına gelmez. Son test seti, geliştirme süresince kilitli tutulmalıdır.

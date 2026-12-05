# RefBoard

**PureRef + Figma** tarzı yerel referans panosu: görselleri sürükle-bırak ya da Pinterest'ten içe aktar,
çerçeveler, notlar ve oklarla düzenle. Claude Code, Gemini gibi yapay zekâ ajanları da panoyu
`refboard_cli.py` üzerinden düzenleyebilir.

## Kurulum (Windows)
PowerShell'i aç ve şunu yapıştır:
```powershell
irm https://raw.githubusercontent.com/krstalacam/RefBoard/main/get-refboard.ps1 | iex
```
Kurulum penceresi açılır: klasörü seç (ör. `D:\RefBoard`), **Kur**'a bas. Bitince RefBoard kendiliğinden açılır.
Yönetici izni de Python da gerekmez (kurulumla gelir).

İstersen [RefBoard-Setup.exe](https://github.com/krstalacam/RefBoard/releases/download/feed/RefBoard-Setup.exe)'yi
tarayıcıdan da indirebilirsin; imzasız olduğu için Windows SmartScreen "Ek bilgi → Yine de çalıştır" isteyebilir.

RefBoard kendini otomatik günceller: yeni sürüm arka planda iner, altta **"Güncelleme hazır · Yeniden başlat"** çıkar.
Basınca (ya da uygulamayı bir sonraki açışta) "RefBoard güncelleniyor" ekranı açılır; yeni sürüm açılmazsa önceki sürüme dönülür.
Panoların ve görsellerin kurulum klasöründeki `data\` içinde durur, güncellemeler onlara dokunmaz.

Kaldırmak için: **Ayarlar → Uygulamalar → RefBoard → Kaldır** (verilerini saklamayı seçebilirsin).

## Özellikler
- **İçe aktarma:** Pinterest pano/pin linki, görsel URL'si, sürükle-bırak veya `Ctrl+V`. Görseller yerel kütüphanede saklanır, projeler arasında tekrar kullanılır.
- **Pano:** çerçeveler, notlar, oklar; orta tuş / `Space` + sürükle ile kaydır, tekerlekle yakınlaş (%7–800).
  `G` gri ton, `F` sığdır, `P` ızgara diz, `Tab` panelleri gizle.
- **Geçmiş:** her değişiklik geri alınabilir; yedekler; ajanların yaptığı işler adlarıyla görünür.
- **Dışa aktarma:** tam pano veya tek çerçeve için yüksek çözünürlüklü PNG; Blender/Unity için klasörlere dışa aktarma.
- **Ajanlar:** RefBoard, Claude Code ve Gemini için skill'ini kendisi kurar ve günceller; diğer ajanlar
  `refboard_cli.py register` ile kendini tanıtır. Ayrıntılar: [AGENT_GUIDE.md](AGENT_GUIDE.md).

## Geliştirme
```powershell
pip install -r release\requirements.txt
python server.py            # http://127.0.0.1:8765
```
`RefBoard.exe` (masaüstü penceresi) kaynak klasörde de çalışır: `launcher_src.cs` + `launcher_install.cs`.

**Yeni sürüm yayınlamak:** `release.cmd --notes "Ne değişti"`. Sürümü artırır, gömülü Python + paketler, uygulama
zip'i ve `RefBoard-Setup.exe`'yi derler, GitHub'daki `feed` sürümüne yükler ve commit + push yapar.
Kurulu RefBoard'lar 6 saatte bir (ve her açılışta) `latest.json`'a bakar.

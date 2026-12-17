"""
TKGM satış işi — Parsel Sorgu "Analiz" verisini (parsel koordinatı + o yıl
gerçekleşen satış adedi) tkgm_satis tablosuna yazar.

03.12.2026 — Meltem: Revy'de ilanın arşive düşmesi satış demek değil. Muhit
bazında resmi satış adedini Revy aktif stok / ilan çıkışlarıyla karşılaştırmak
için. Temmuz 2026'da Balçova için elle denenmişti (2025: 792 parsel, 1.119 satış).

Mahalle eşleştirmesi burada YAPILMAZ (TKGM parsel servisi günde 250 sorgu ile
sınırlı); parseller SQL tarafında Revy koordinatlarından çizilen muhitlere
yerleştirilir. İlçe ve yıl başına tek istek atılır.

Ortam değişkenleri:
  TKGM_ILCE_IDS  TKGM ilçe id'leri, virgülle (Balçova 537, Bornova 541, Karşıyaka 550, Konak 554)
                 Not: Revy'nin ilçe id'leri farklıdır (Bornova Revy'de 493).
  YILLAR         virgülle (varsayılan 2025)
  ANALIZ_TIP     TKGM analiz tipi (varsayılan 4 = Bağımsız Bölüm Satış)
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
for p in (ROOT_DIR, ROOT_DIR / "core"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from revy_sync import get_supabase  # noqa: E402

URL = "https://cbsapi.tkgm.gov.tr/megsiswebapi.v3.1/api/analiz"
HEADERS = {
    "Origin": "https://parselsorgu.tkgm.gov.tr",
    "Referer": "https://parselsorgu.tkgm.gov.tr/",
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36",
}
ILCELER = [int(x) for x in os.environ.get("TKGM_ILCE_IDS", "541").split(",") if x.strip()]
YILLAR = [int(x) for x in os.environ.get("YILLAR", "2025").split(",") if x.strip()]
ANALIZ_TIP = int(os.environ.get("ANALIZ_TIP", "4") or 4)
TABLO = "tkgm_satis"


def kayitlari_bul(j):
    """Yanıt bir liste ya da içinde liste olan bir sözlük olabilir; parselId taşıyan listeyi bulur."""
    if isinstance(j, list):
        if j and isinstance(j[0], dict) and "parselId" in j[0]:
            return j
        for x in j:
            r = kayitlari_bul(x)
            if r:
                return r
    elif isinstance(j, dict):
        for v in j.values():
            r = kayitlari_bul(v)
            if r:
                return r
    return []


def cek(ilce, yil):
    params = {"AnalizTip": ANALIZ_TIP, "Yil": yil, "IlceId": ilce}
    for deneme in range(3):
        try:
            r = requests.get(URL, params=params, headers=HEADERS, timeout=90)
        except requests.RequestException as e:
            # TKGM bazen yanıt vermiyor: işi düşürme, bekleyip yeniden dene
            print(f"  ! bağlantı hatası (deneme {deneme + 1}) — {type(e).__name__}", flush=True)
            r = None
            time.sleep(30 * (deneme + 1))
            continue
        if r.status_code == 200:
            try:
                return kayitlari_bul(r.json()), r
            except ValueError:
                print(f"  ! JSON değil: {r.text[:200]!r}", flush=True)
                return [], r
        if r.status_code == 400 and "Ending Year" in r.text:
            return [], r
        print(f"  ! HTTP {r.status_code} (deneme {deneme + 1}) — {r.text[:150]!r}", flush=True)
        time.sleep(15 * (deneme + 1))
    return [], r


def main():
    supa = get_supabase()
    simdi = datetime.now(timezone.utc).isoformat()
    for ilce in ILCELER:
        for yil in YILLAR:
            kay, r = cek(ilce, yil)
            if not kay:
                if r is not None and r.status_code == 400 and "Ending Year" in r.text:
                    print(f"ilçe {ilce} · {yil}: TKGM bu yılı henüz yayımlamadı", flush=True)
                    continue
                print(f"ilçe {ilce} · {yil}: kayıt yok (HTTP {getattr(r, 'status_code', '?')})", flush=True)
                if r is not None and r.status_code == 200:
                    print(f"  yanıtın başı: {r.text[:300]!r}", flush=True)
                continue
            satir = []
            for i, o in enumerate(kay):
                satir.append({
                    "analiz_tip": ANALIZ_TIP, "yil": yil, "ilce_tkgm": ilce, "sira": i,
                    "parsel_id": o.get("parselId"),
                    "enlem": o.get("enlem"), "boylam": o.get("boylam"),
                    "sayi": o.get("sayi"), "ham": o, "cekildi": simdi,
                })
            # önce bu ilçe/yıl/tipin eski satırlarını sil, sonra yaz (yeniden çekimde çift olmasın)
            supa.table(TABLO).delete().eq("analiz_tip", ANALIZ_TIP).eq("yil", yil).eq("ilce_tkgm", ilce).execute()
            for k in range(0, len(satir), 500):
                supa.table(TABLO).insert(satir[k:k + 500]).execute()
            tekil = len({s["parsel_id"] for s in satir})
            toplam = sum(int(s["sayi"] or 0) for s in satir)
            print(f"ilçe {ilce} · {yil}: {len(satir)} satır · {tekil} tekil parsel · toplam satış {toplam}", flush=True)
            time.sleep(5)
    print("✅ Bitti", flush=True)


if __name__ == "__main__":
    main()

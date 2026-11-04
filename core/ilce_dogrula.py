# core/ilce_dogrula.py
# -*- coding: utf-8 -*-
"""
İlçe ↔ mahalle ÇELİŞKİ düzeltici (04.11.2026, Meltem: "Dedebaşı-Nergis
bölgeleri (Karşıyaka) bazen Bornova bazen Buca başlığında karşıma çıkıyor").

Sorun: mail okuyucu (yapay zekâ) talebin ilçesini tahmin ediyor; mail metninde
ilçe hiç geçmediği halde (yalnız mahalle adları yazılmışken) uydurma bir ilçe
yazabiliyor. Mahalle sözlüğü (core/data/izmir_mahalleler.json) yalnız ilçe
BOŞ kaldığında devreye giriyordu.

Kural (güvenli, iki şartlı):
  1. Metinde adı AÇIKÇA geçen ilçe daima doğru kabul edilir (kullanıcı yazmıştır).
  2. Yalnız metinde HİÇ geçmeyen (tahmin edilmiş) bir ilçe varsa ve talebin mahalle
     alanındaki mahalle adları sözlükte TEK BİR ilçeye aitse, tahmin edilen ilçe
     sözlüğün ilçesiyle değiştirilir/tamamlanır.
Birden çok ilçede bulunan mahalle adları ("Atatürk Mah." gibi) ve ilçe adıyla
aynı olan mahalle adları hiç kullanılmaz.
"""
import json
import os
import re
from functools import lru_cache

_JSON_YOLU = os.path.join(os.path.dirname(__file__), "data", "izmir_mahalleler.json")
_EK_KELIMELER = {"mah", "mahallesi", "mahalle", "mh"}
_HARF = "0-9a-zçğıöşü"


def _norm(s):
    s = str(s or "").replace("İ", "i").replace("I", "ı").lower()
    s = re.sub(rf"[^{_HARF}]+", " ", s)
    return " ".join(t for t in s.split() if t not in _EK_KELIMELER)


@lru_cache(maxsize=1)
def _indeks():
    """(derlenmiş_kalıp | None, {normalize_mahalle: ilçe}) — yalnız benzersiz mahalle adları."""
    try:
        with open(_JSON_YOLU, encoding="utf-8") as f:
            veri = json.load(f)
    except Exception:       # noqa: BLE001 — sözlük yoksa düzeltme yapılmaz
        return None, {}
    ilce_adlari = {_norm(i) for i in veri}
    ad_ilceler = {}
    for ilce, mahalleler in veri.items():
        for m in mahalleler:
            k = _norm(m)
            if len(k) < 4 or k in ilce_adlari:
                continue
            ad_ilceler.setdefault(k, set()).add(ilce)
    benzersiz = {k: next(iter(v)) for k, v in ad_ilceler.items() if len(v) == 1}
    if not benzersiz:
        return None, {}
    kalip = re.compile(
        rf"(?<![{_HARF}])(" + "|".join(re.escape(k) for k in sorted(benzersiz, key=len, reverse=True))
        + rf")(?![{_HARF}])"
    )
    return kalip, benzersiz


@lru_cache(maxsize=4096)
def mahalle_ilceleri(metin):
    """Metindeki (benzersiz) mahalle adlarının ilçeleri, görülme sırasıyla, tekrarsız. Tuple döner."""
    kalip, harita = _indeks()
    if not kalip or not metin:
        return ()
    sonuc = []
    for m in kalip.finditer(_norm(metin)):
        i = harita[m.group(1)]
        if i not in sonuc:
            sonuc.append(i)
    return tuple(sonuc)


def _metinde_gecer(ilce, norm_metin):
    n = _norm(ilce)
    return bool(n) and re.search(rf"(?<![{_HARF}]){re.escape(n)}", norm_metin) is not None


def duzelt(ilce, ilceler, bolge_mahalle, metin=""):
    """(ilce, ilceler, degisti). ilceler liste; metin = talebin tamamı (konu, özet, mail gövdesi vb.)."""
    mevcut = []
    for i in [ilce] + list(ilceler or []):
        i = (i or "").strip() if isinstance(i, str) else ""
        if i and i not in mevcut:
            mevcut.append(i)
    m_ilceler = list(mahalle_ilceleri(str(bolge_mahalle or "")))
    if not m_ilceler:
        return ilce, list(ilceler or []), False
    norm_metin = _norm(f"{metin} {bolge_mahalle}")
    destekli = [i for i in mevcut if _metinde_gecer(i, norm_metin)]
    if mevcut and len(destekli) == len(mevcut):
        return ilce, list(ilceler or []), False          # tüm ilçeler metinde açıkça yazılı → dokunma
    yeni = destekli + [m for m in m_ilceler if m not in destekli]
    if set(yeni) == set(mevcut):
        return ilce, list(ilceler or []), False
    yeni_ilce = ilce if ilce in destekli else yeni[0]
    return yeni_ilce, yeni, True


def kayitlari_duzelt(satirlar):
    """alici_talepleri / portfoyler satırlarını (Supabase'ten gelen sözlükler) YERİNDE düzeltir:
    ilce ve ilceler alanları mahalle sözlüğüyle çelişen tahmini ilçeden arındırılır. Hata olursa
    satıra dokunmaz. Düzeltilen satırların sayısını döner."""
    sayac = 0
    for v in satirlar or []:
        try:
            bm = v.get("bolge_mahalle")
            if not bm:
                continue
            ilceler = v.get("ilceler") if isinstance(v.get("ilceler"), list) else []
            metin = " ".join(str(v.get(a) or "") for a in ("ozet", "mail_konusu", "mail_icerigi", "ozel_kriterler"))
            yeni_ilce, yeni_ilceler, degisti = duzelt(v.get("ilce") or "", ilceler, bm, metin)
            if degisti:
                v["ilce"], v["ilceler"] = yeni_ilce, list(yeni_ilceler)
                sayac += 1
        except Exception:       # noqa: BLE001
            continue
    return sayac

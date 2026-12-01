/* Zeta Radar · FSBO / Startkey ilan listesi (İlan Defteri düzeni) */
(function () {
  'use strict';
  var CFG = window.ZR_ILAN; // { tur:'fsbo'|'startkey', marka:'mulk_sahibi'|'startkey', sayfa, baslik } ya da { mod:'favori' }
  var Z = window.ZR, $ = function (id) { return document.getElementById(id); };
  var bolgem = [], varsayilanMi = false, gecici = '', tumu = [], goster = 60;
  var F = { ilce: '', islem: '', oda: [], tur: [], yas: [], site: '', esyali: '', kullanim: [], ozel: [], f1: '', f2: '', m1: '', m2: '', ara: '', sira: 'yeni' };
  var ODALAR = ['1+0', '1+1', '2+1', '3+1', '4+1', '5+'];
  var OZELLIKLER = ['Asansör', 'Otopark', 'Doğalgaz', 'Balkon', 'Ebeveyn banyosu', 'Krediye uygun', 'Havuz', 'Güvenlik', 'Deniz manzarası', 'Metroya yakın', 'Teras', 'Bahçe', 'Takas'];
  var DURUMLAR = [['aranmadi', 'Aranmadı', '#5C6578'], ['ulasilamadi', 'Ulaşılamadı', '#B08400'], ['gorusuldu', 'Görüşüldü', '#2D5FA8'],
    ['yetki_gorusmesi', 'Yetki görüşmesi', '#7A5C8E'], ['yetki_alindi', 'Yetki alındı', '#1F7A5C'], ['olumsuz', 'Olumsuz', '#B4365F']];
  var ARAMALAR = DURUMLAR.slice(0, 3);
  var ASAMALAR = [['randevu_gorusmesi', 'Randevu görüşmesi', '#2D5FA8'], ['ilk_sunum', 'İlk sunum', '#7A5C8E'], ['yetki_gorusmesi', 'Yetki görüşmesi', '#B08400'],
    ['portfoyde', 'Portföyde', '#1F7A5C'], ['iptal', 'İptal', '#B4365F']];
  var takipBenim = {}, takipDiger = {}, takipListe = [], gorunum = 'tum', durumF = '';
  var TS = { sira: 'son', asama: '', ara: '', gor: 'kart' };
  try { if (localStorage.getItem('zr_takip_gor') === 'liste') TS.gor = 'liste'; } catch (e) {}
  function durumBilgi(k) { return DURUMLAR.find(function (d) { return d[0] === k; }) || DURUMLAR[0]; }
  function asamaBilgi(k) { return ASAMALAR.find(function (d) { return d[0] === k; }) || null; }
  function sekmeSay() { var e = $('sekmeSay'); if (e) e.textContent = takipListe.length; }
  function fsboMu() { return CFG.tur === 'fsbo' || CFG.mod === 'takip'; }
  function takipYukle() {
    if (!fsboMu()) return Promise.resolve();
    return Promise.all([Z.sb.rpc('zr_fsbo_takiplerim'), Z.sb.rpc('zr_fsbo_takip_ozet')]).then(function (r) {
      if (r[0].error || r[1].error) { Z.bildir('Takip bilgisi alınamadı: ' + ((r[0].error || r[1].error).message || '')); return; }
      takipBenim = {}; takipDiger = {};
      takipListe = (r[0].data || []).map(function (v) { v = hazirla(v); takipBenim[String(v.id)] = v.takip; return v; });
      Z.takipSayYaz(takipListe.length); sekmeSay();
      (r[1].data || []).forEach(function (t) { (takipDiger[t.ilan_id] = takipDiger[t.ilan_id] || []).push(t); });
    });
  }

  // Favoriler sayfası bu dosyayı yalnızca satır + detay görünümü için kullanır
  window.ZR_ILAN_UI = {
    hazirla: function (v) { return hazirla(v); }, satir: function (v) { return satir(v); },
    ayarla: function (l) { tumu = l; hashKontrol(); }, baslat: function () { window.addEventListener('hashchange', hashKontrol); }
  };
  if (CFG.mod === 'takip') ZR.basla('fsbo').then(function () { return takipYukle(); }).then(function () {
    window.addEventListener('hashchange', hashKontrol); ciz(); hashKontrol();
  });
  if (!CFG.mod) ZR.basla(CFG.sayfa).then(function () {
    return Z.sb.rpc('zr_pazar_bolgeleri', { p_tur: CFG.tur }).then(function (r) {
      bolgem = (r.data || []).map(Z.ilceNorm);
      if (bolgem.length) return;
      return Z.sb.rpc('zr_bolgelerim').then(function (r2) {
        bolgem = (r2.data || []).map(Z.ilceNorm).slice(0, 4);
        varsayilanMi = bolgem.length > 0;
      });
    }).then(function () { return takipYukle(); }).then(function () { aracCiz(); bolgeBarCiz(); yukle(); window.addEventListener('hashchange', hashKontrol); });
  });

  /* ── veri ── */
  function etkinIlceler() { var l = bolgem.slice(); if (gecici && l.indexOf(gecici) < 0) l.push(gecici); return l; }
  function yukle() {
    var il = etkinIlceler();
    if (!il.length) { $('liste').innerHTML = '<div class="kutu bos">Henüz bölge seçmedin.<br><button class="link-btn" id="ilkSec">Bölgelerini seç</button></div>'; $('ilkSec').onclick = bolgeModal; $('sayac').textContent = ''; return; }
    $('liste').innerHTML = '<div class="yukleniyor">İlanlar yükleniyor…</div>';
    Z.sb.rpc('zr_pazar_ilanlar', { p_marka: CFG.marka, p_ilceler: il }).then(function (r) {
      if (r.error) { $('liste').innerHTML = '<div class="hata">İlanlar alınamadı: ' + Z.esc(r.error.message) + '</div>'; return; }
      tumu = (r.data || []).map(hazirla);
      goster = 60; aracCiz(); ciz(); hashKontrol();
    });
  }
  function sayi(v) { if (v === null || v === undefined || v === '') return null; var n = parseFloat(String(v).replace(/\s/g, '')); return isNaN(n) ? null : n; }
  function tarihCoz(s) {
    s = String(s || '').trim(); if (!s) return null;
    var m = s.match(/^(\d{1,2})[./-](\d{1,2})[./-](\d{4})/);
    if (m) return new Date(+m[3], +m[2] - 1, +m[1]);
    var d = new Date(s); return isNaN(d) ? null : d;
  }
  function hazirla(v) {
    v._fiyat = sayi(v.fiyat);
    v._birim = sayi(v.birim_fiyat);
    v._m2 = sayi(v.m2);
    if (v._birim === null && v._fiyat && v._m2) v._birim = v._fiyat / v._m2;
    var gun = sayi(v.ilan_suresi);
    if (gun === null) { var t = tarihCoz(v.ilan_tarihi); if (t) gun = Math.max(0, Math.floor((Date.now() - t.getTime()) / 86400000)); }
    v._gun = gun;
    v._oda = String(v.oda_sayisi || '').replace(/\s/g, '');
    v._islem = Z.islemNorm(v);
    // Revy bazı ilanlarda işlem tipini ters veriyor (ör. 44 M TL "Kiralık"). Fiyattan düzelt.
    var arsa = /arsa|tarla|bağ|bahçe|zeytin/i.test(String(v.mulk_tipi || '') + ' ' + String(v.mulk_turu || ''));
    if (v._islem === 'Kiralık' && v._fiyat >= 1000000) { v._islemRevy = v._islem; v._islem = 'Satılık'; }
    else if (v._islem === 'Satılık' && v._fiyat > 0 && v._fiyat < 200000 && !arsa) { v._islemRevy = v._islem; v._islem = 'Kiralık'; }
    v._ilce = Z.ilceNorm(v.ilce);
    var m = String(v.ilan_linki || '').match(/(\d{6,})(?!.*\d{6,})/);
    v._no = m ? m[1] : '';
    var rd = v.rd || {};
    v._foto = rd.foto || '';
    v._fotoSayi = rd.foto_sayi || 0;
    v._ozel = rd.ozellikler || [];
    v._detayVar = !!rd.detay_var;
    v._fd = fiyatDegisim(rd.fiyat_gecmis);
    return v;
  }
  function fiyatDegisim(f) {
    if (!f || !f.length) return null;
    var say = function (x) { return +String(x || '').replace(/\D/g, '') || 0; };
    var tarih = function (t) { var m = String(t || '').match(/(\d{2})\.(\d{2})\.(\d{4})/); return m ? m[3] + m[2] + m[1] : ''; };
    var l = f.slice().sort(function (a, b) { return tarih(a.tarih).localeCompare(tarih(b.tarih)); });
    var ilk = say(l[0].eski), son = say(l[l.length - 1].yeni);
    if (!ilk || !son || ilk === son) return null;
    return { ilk: ilk, son: son, oran: (son - ilk) / ilk * 100 };
  }
  function tl(n) { return n === null || n === undefined ? '-' : Math.round(n).toLocaleString('tr-TR') + ' TL'; }
  function baslik(v) {
    var tur = String(v.mulk_turu || v.mulk_tipi || '').trim();
    return [v._islem !== 'Belirsiz' ? v._islem : '', v.oda_sayisi, tur].filter(Boolean).join(' ') || 'İlan';
  }
  function yer(v) { return [v._ilce, v.mahalle].filter(Boolean).join(' · '); }
  function evet(x) { var s = Z.trKucuk(x); return s === 'evet' || s === 'var' || s === 'true' || s === '1'; }

  /* ── süzme ── */
  var YAS = [['0-5', '0–5 yaş', 0, 5], ['6-10', '6–10 yaş', 6, 10], ['11-20', '11–20 yaş', 11, 20], ['21+', '21 yaş ve üzeri', 21, 999]];
  function odaUyar(v) {
    if (!F.oda.length) return true;
    return F.oda.some(function (o) {
      if (o === '5+') return /^([5-9]|\d{2})\+/.test(v._oda);
      return v._oda.indexOf(o) === 0;
    });
  }
  function yasUyar(v) {
    if (!F.yas.length) return true;
    var y = sayi(String(v.bina_yasi || '').replace(/[^\d]/g, '') || (/s[ıi]f[ıi]r/i.test(v.bina_yasi || '') ? 0 : ''));
    if (y === null) return false;
    return F.yas.some(function (k) { var a = YAS.find(function (x) { return x[0] === k; }); return y >= a[2] && y <= a[3]; });
  }
  function evetHayir(x) { var s = Z.trKucuk(String(x || '').trim()); if (!s) return ''; return (s === 'evet' || s === 'var' || s === 'true' || s === '1') ? 'Evet' : (s === 'hayır' || s === 'hayir' || s === 'yok' || s === 'false' || s === '0') ? 'Hayır' : ''; }
  function turDeger(v) { var t = String(v.mulk_turu || v.mulk_tipi || '').trim(); return t ? t.charAt(0).toLocaleUpperCase('tr-TR') + t.slice(1) : 'Belirtilmemiş'; }
  function kullanimDeger(v) { return Z.ilceNorm(String(v.kullanim_durumu || '').trim()) || 'Belirtilmemiş'; }
  function liste() {
    var ara = Z.norm(F.ara), f1 = sayi(F.f1), f2 = sayi(F.f2), m1 = sayi(F.m1), m2 = sayi(F.m2);
    var l = tumu.filter(function (v) {
      if (F.ilce && v._ilce !== F.ilce) return false;
      if (F.islem && v._islem !== F.islem) return false;
      if (F.tur.length && F.tur.indexOf(turDeger(v)) < 0) return false;
      if (!odaUyar(v)) return false;
      if (!yasUyar(v)) return false;
      if (F.site && evetHayir(v.site_icerisinde) !== F.site) return false;
      if (F.esyali && evetHayir(v.esyali) !== F.esyali) return false;
      if (F.ozel.length && !F.ozel.every(function (o) { return v._ozel.indexOf(o) >= 0; })) return false;
      if (F.kullanim.length && F.kullanim.indexOf(kullanimDeger(v)) < 0) return false;
      if (f1 !== null && (v._fiyat === null || v._fiyat < f1)) return false;
      if (f2 !== null && (v._fiyat === null || v._fiyat > f2)) return false;
      if (m1 !== null && (v._m2 === null || v._m2 < m1)) return false;
      if (m2 !== null && (v._m2 === null || v._m2 > m2)) return false;
      if (ara && Z.norm([v.mahalle, v._ilce, v.ofis, v.talep_eden_danisan, v._no, baslik(v)].join(' ')).indexOf(ara) < 0) return false;
      return true;
    });
    var s = {
      yeni: function (a, b) { return (a._gun === null ? 9e9 : a._gun) - (b._gun === null ? 9e9 : b._gun); },
      artan: function (a, b) { return (a._fiyat || 9e15) - (b._fiyat || 9e15); },
      azalan: function (a, b) { return (b._fiyat || 0) - (a._fiyat || 0); },
      birim: function (a, b) { return (a._birim || 9e15) - (b._birim || 9e15); },
      m2: function (a, b) { return (b._m2 || 0) - (a._m2 || 0); },
      dusen: function (a, b) { return ((a._fd && a._fd.oran < 0) ? a._fd.oran : 0) - ((b._fd && b._fd.oran < 0) ? b._fd.oran : 0); }
    }[F.sira];
    return l.sort(s);
  }
  function aktifFiltreSay() {
    return (F.islem ? 1 : 0) + (F.tur.length ? 1 : 0) + (F.oda.length ? 1 : 0) + (F.yas.length ? 1 : 0) + (F.site ? 1 : 0) + (F.esyali ? 1 : 0) +
      (F.kullanim.length ? 1 : 0) + (F.ozel.length ? 1 : 0) + (F.f1 || F.f2 ? 1 : 0) + (F.m1 || F.m2 ? 1 : 0);
  }

  /* ── araç çubuğu ── */
  function acilir(ad, etiket, ic, dolu) {
    return '<details class="il-acl' + (dolu ? ' dolu' : '') + '" data-ad="' + ad + '"><summary>' + etiket + ' <span aria-hidden="true">▾</span></summary><div class="il-panel">' + ic + '</div></details>';
  }
  function kutular(ad, liste, secili) {
    return liste.map(function (x) {
      var d = Array.isArray(x) ? x[0] : x, t = Array.isArray(x) ? x[1] : x;
      return '<label><input type="checkbox" data-f="' + ad + '" value="' + Z.esc(d) + '"' + (secili.indexOf(d) >= 0 ? ' checked' : '') + '>' + Z.esc(t) + '</label>';
    }).join('');
  }
  function radyolar(ad, secenek, deger) {
    return secenek.map(function (x) {
      return '<label><input type="radio" name="r-' + ad + '" data-f="' + ad + '" value="' + x[0] + '"' + (deger === x[0] ? ' checked' : '') + '>' + x[1] + '</label>';
    }).join('');
  }
  function aralik(a, b, va, vb, birim) {
    return '<div class="il-aralik"><input data-f="' + a + '" inputmode="numeric" placeholder="en az" value="' + (va ? (+va).toLocaleString('tr-TR') : '') + '" aria-label="En az ' + birim + '"><span>–</span>' +
      '<input data-f="' + b + '" inputmode="numeric" placeholder="en çok" value="' + (vb ? (+vb).toLocaleString('tr-TR') : '') + '" aria-label="En çok ' + birim + '"><small>' + birim + '</small></div>';
  }
  function say(n) { return n ? ' <b class="il-say">' + n + '</b>' : ''; }
  function aracCiz() {
    var acik = Array.prototype.map.call(document.querySelectorAll('.il-acl[open]'), function (d) { return d.getAttribute('data-ad'); });
    var kullanimlar = {};
    tumu.forEach(function (v) { kullanimlar[kullanimDeger(v)] = (kullanimlar[kullanimDeger(v)] || 0) + 1; });
    var turler = {};
    tumu.forEach(function (v) { if (F.islem && v._islem !== F.islem) return; var t = turDeger(v); turler[t] = (turler[t] || 0) + 1; });
    F.tur.forEach(function (t) { if (!turler[t]) turler[t] = 0; });
    var tListe = Object.keys(turler).sort(function (a, b) { return turler[b] - turler[a]; }).map(function (k) { return [k, k + ' (' + turler[k] + ')']; });
    var kListe = Object.keys(kullanimlar).sort(function (a, b) { return kullanimlar[b] - kullanimlar[a]; }).map(function (k) { return [k, k + ' (' + kullanimlar[k] + ')']; });
    $('arac').innerHTML =
      '<div class="il-satir"><input type="search" id="aAra" placeholder="mahalle, ofis, ilan no…" aria-label="Ara" value="' + Z.esc(F.ara) + '">' +
      '<select id="aIlce" aria-label="İlçe"></select>' +
      '<select id="aSira" aria-label="Sırala"><option value="yeni">En yeni</option><option value="artan">Fiyat (artan)</option><option value="azalan">Fiyat (azalan)</option><option value="birim">m² fiyatı (artan)</option><option value="m2">m² (büyükten küçüğe)</option><option value="dusen">Fiyatı düşenler önce</option></select></div>' +
      '<div class="il-satir">' +
      '<div class="segment" role="group" aria-label="İşlem">' + ['', 'Satılık', 'Kiralık'].map(function (x) { return '<button data-islem="' + x + '"' + (F.islem === x ? ' class="aktif"' : '') + '>' + (x || 'Tümü') + '</button>'; }).join('') + '</div>' +
      acilir('tur', 'Mülk türü' + say(F.tur.length), kutular('tur', tListe, F.tur), F.tur.length) +
      acilir('oda', 'Oda' + say(F.oda.length), kutular('oda', ODALAR, F.oda), F.oda.length) +
      acilir('fiyat', 'Fiyat' + say(F.f1 || F.f2 ? '✓' : ''), aralik('f1', 'f2', F.f1, F.f2, 'TL'), F.f1 || F.f2) +
      acilir('m2', 'm²' + say(F.m1 || F.m2 ? '✓' : ''), aralik('m1', 'm2', F.m1, F.m2, 'm²'), F.m1 || F.m2) +
      acilir('yas', 'Bina yaşı' + say(F.yas.length), kutular('yas', YAS.map(function (y) { return [y[0], y[1]]; }), F.yas), F.yas.length) +
      acilir('site', 'Site içi' + say(F.site ? '✓' : ''), radyolar('site', [['', 'Farketmez'], ['Evet', 'Site içinde'], ['Hayır', 'Site dışında']], F.site), F.site) +
      acilir('kullanim', 'Kullanım' + say(F.kullanim.length), kutular('kullanim', kListe, F.kullanim), F.kullanim.length) +
      acilir('esyali', 'Eşyalı' + say(F.esyali ? '✓' : ''), radyolar('esyali', [['', 'Farketmez'], ['Evet', 'Eşyalı'], ['Hayır', 'Eşyasız']], F.esyali), F.esyali) +
      acilir('ozel', 'Özellikler' + say(F.ozel.length), '<div class="il-alt" style="padding:6px 9px">Revy\'den okunan ilanlarda çalışır; seçtiklerinin hepsi aranır.</div>' + kutular('ozel', OZELLIKLER, F.ozel), F.ozel.length) +
      (aktifFiltreSay() ? '<button class="link-btn" id="aTemizle">Filtreleri temizle</button>' : '') +
      '</div>';
    $('aSira').value = F.sira;
    ilceSecenek();
    acik.forEach(function (a) { var d = document.querySelector('.il-acl[data-ad="' + a + '"]'); if (d) d.open = true; });
    var t; $('aAra').oninput = function () { var v = this.value; clearTimeout(t); t = setTimeout(function () { F.ara = v; goster = 60; ciz(); }, 200); };
    $('aSira').onchange = function () { F.sira = this.value; ciz(); };
    $('aIlce').onchange = function () { var v = this.value; if (v === '@gecici') { geciciSec(); return; } F.ilce = v; goster = 60; ciz(); };
    if ($('aTemizle')) $('aTemizle').onclick = function () { F.islem = ''; F.tur = []; F.oda = []; F.yas = []; F.site = ''; F.esyali = ''; F.ozel = []; F.kullanim = []; F.f1 = F.f2 = F.m1 = F.m2 = ''; goster = 60; aracCiz(); ciz(); };
    $('arac').querySelectorAll('[data-islem]').forEach(function (b) { b.onclick = function () { F.islem = b.getAttribute('data-islem'); goster = 60; aracCiz(); ciz(); }; });
    $('arac').querySelectorAll('.il-acl').forEach(function (d) {
      d.addEventListener('toggle', function () { if (d.open) $('arac').querySelectorAll('.il-acl').forEach(function (x) { if (x !== d) x.open = false; }); });
    });
    $('arac').querySelectorAll('input[type=checkbox][data-f]').forEach(function (i) {
      i.onchange = function () {
        var a = i.getAttribute('data-f'), dz = F[a], k = dz.indexOf(i.value);
        if (i.checked && k < 0) dz.push(i.value); else if (!i.checked && k >= 0) dz.splice(k, 1);
        goster = 60; aracCiz(); ciz();
      };
    });
    $('arac').querySelectorAll('input[type=radio][data-f]').forEach(function (i) {
      i.onchange = function () { F[i.getAttribute('data-f')] = i.value; goster = 60; aracCiz(); ciz(); };
    });
    var fz;
    $('arac').querySelectorAll('.il-aralik input').forEach(function (i) {
      i.oninput = function () {
        var temiz = i.value.replace(/\D/g, ''); i.value = temiz ? (+temiz).toLocaleString('tr-TR') : '';
        F[i.getAttribute('data-f')] = temiz;
        clearTimeout(fz); fz = setTimeout(function () { goster = 60; ciz(); ozetGuncelle(); }, 350);
      };
    });
  }
  function ozetGuncelle() {
    var s = function (ad, dolu, metin) { var d = document.querySelector('.il-acl[data-ad="' + ad + '"]'); if (!d) return; d.classList.toggle('dolu', !!dolu); d.querySelector('summary').innerHTML = metin + say(dolu ? '✓' : '') + ' <span aria-hidden="true">▾</span>'; };
    s('fiyat', F.f1 || F.f2, 'Fiyat'); s('m2', F.m1 || F.m2, 'm²');
  }
  document.addEventListener('click', function (e) {
    if (!e.target.closest || e.target.closest('.il-acl')) return;
    document.querySelectorAll('.il-acl[open]').forEach(function (d) { d.open = false; });
  });
  function ilceSecenek() {
    var il = etkinIlceler();
    $('aIlce').innerHTML = '<option value="">Tüm bölgelerim (' + il.length + ')</option>' +
      il.map(function (i) { return '<option' + (F.ilce === i ? ' selected' : '') + '>' + Z.esc(i) + (i === gecici && bolgem.indexOf(i) < 0 ? ' (geçici)' : '') + '</option>'; }).join('') +
      '<option value="@gecici">+ Başka ilçeye bak…</option>';
  }
  function geciciSec() {
    var z = document.createElement('div'); z.className = 'modal-zemin';
    z.innerHTML = '<div class="modal" role="dialog" aria-modal="true" aria-labelledby="gB"><h3 id="gB">Başka ilçeye bak</h3><p>Bugün bakmak istediğin ilçeyi seç. Kaydedilmez, bölgelerin değişmez.</p>' +
      '<div class="ilce-sec">' + Z.IZMIR_ILCELERI.filter(function (i) { return bolgem.indexOf(i) < 0; }).map(function (i) { return '<label><input type="radio" name="gi" value="' + Z.esc(i) + '"' + (gecici === i ? ' checked' : '') + '>' + Z.esc(i) + '</label>'; }).join('') + '</div>' +
      '<div class="modal-dip">' + (gecici ? '<button class="btn" id="gKaldir">Geçiciyi kaldır</button>' : '') + '<button class="btn" id="gVaz">Vazgeç</button><button class="btn ana" id="gTamam">Göster</button></div></div>';
    document.body.appendChild(z);
    var kapat = function () { z.remove(); ilceSecenek(); };
    z.onclick = function (e) { if (e.target === z) kapat(); };
    z.querySelector('#gVaz').onclick = kapat;
    if (z.querySelector('#gKaldir')) z.querySelector('#gKaldir').onclick = function () { gecici = ''; F.ilce = ''; z.remove(); ilceSecenek(); yukle(); };
    z.querySelector('#gTamam').onclick = function () {
      var s = z.querySelector('input[name=gi]:checked'); if (!s) return kapat();
      gecici = s.value; F.ilce = gecici; z.remove(); ilceSecenek(); yukle();
    };
  }

  /* ── bölgelerim ── */
  function bolgeBarCiz() {
    var b = $('bolgeBar');
    b.innerHTML = '<span class="bas">' + CFG.baslik + ' bölgelerim (' + bolgem.length + '/4)</span>' +
      (bolgem.map(function (i) { var r = Z.ilceRenk(i); return '<span class="etiket" style="color:' + r + ';background:' + r + '14;border-color:' + r + '40">' + Z.esc(i) + '</span>'; }).join('') || '<span style="font-size:13px;color:var(--yazi3)">Henüz bölge seçmedin.</span>') +
      '<button class="link-btn" id="bDuz">' + (bolgem.length && !varsayilanMi ? 'Düzenle' : 'Bölge seç') + '</button>' +
      (varsayilanMi ? '<span style="font-size:12.5px;color:var(--yazi3)">Talep bölgelerin kullanılıyor; kendi seçimini kaydedebilirsin.</span>' : '');
    $('bDuz').onclick = bolgeModal;
  }
  function bolgeModal() {
    var secili = bolgem.slice();
    var z = document.createElement('div'); z.className = 'modal-zemin';
    z.innerHTML = '<div class="modal" role="dialog" aria-modal="true" aria-labelledby="mB"><h3 id="mB">' + CFG.baslik + ' bölgelerim</h3>' +
      '<p>' + CFG.baslik + ' ilanlarını takip edeceğin en fazla 4 ilçe. Talep / portföy bölgelerinden bağımsızdır.</p><div class="ilce-sec" id="ilceSec"></div>' +
      '<div class="modal-dip"><button class="btn" id="mVaz">Vazgeç</button><button class="btn ana" id="mKay">Kaydet</button></div></div>';
    document.body.appendChild(z);
    function c() {
      z.querySelector('#ilceSec').innerHTML = Z.IZMIR_ILCELERI.map(function (i) {
        var s = secili.indexOf(i) >= 0, p = !s && secili.length >= 4;
        return '<label class="' + (s ? 'secili' : '') + (p ? ' pasif' : '') + '"><input type="checkbox" value="' + Z.esc(i) + '"' + (s ? ' checked' : '') + (p ? ' disabled' : '') + '>' + Z.esc(i) + '</label>';
      }).join('');
    }
    c();
    z.querySelector('#ilceSec').onchange = function (e) {
      var v = e.target.value;
      if (e.target.checked) { if (secili.length < 4) secili.push(v); } else secili = secili.filter(function (x) { return x !== v; });
      c();
    };
    var kapat = function () { z.remove(); };
    z.onclick = function (e) { if (e.target === z) kapat(); };
    z.querySelector('#mVaz').onclick = kapat;
    z.querySelector('#mKay').onclick = function () {
      var btn = this; btn.disabled = true; btn.textContent = 'Kaydediliyor…';
      Z.sb.rpc('zr_pazar_bolge_kaydet', { p_tur: CFG.tur, p_ilceler: secili }).then(function (r) {
        if (r.error) { btn.disabled = false; btn.textContent = 'Kaydet'; Z.bildir('Kaydedilemedi: ' + r.error.message); return; }
        bolgem = (r.data || []).map(Z.ilceNorm); varsayilanMi = false; F.ilce = '';
        kapat(); bolgeBarCiz(); ilceSecenek(); yukle(); Z.bildir('Bölgelerin kaydedildi');
      });
    };
  }

  /* ── liste ── */
  var FOTO_YOK = '<div class="il-foto il-yok">Fotoğraf yok</div>';
  function turOf(v) { return v.marka ? (v.marka === 'startkey' ? 'startkey' : 'fsbo') : CFG.tur; }
  function kalktiMi(v) {
    if (v.aktif === false) return true;
    var g = v.guncelleme_tarihi ? new Date(v.guncelleme_tarihi).getTime() : 0;
    return v.aktif !== undefined && g && (Date.now() - g) > 3 * 86400000;
  }
  function revyUrl(v) {
    var uid = (v.rd || {}).revy_uuid;
    if (uid) return 'https://revy.com.tr/app/portfoy/detay/' + encodeURIComponent(uid);
    if (!v._no) return '';
    return 'https://revy.com.tr/app/portfoy/ilanlar?keyword=' + encodeURIComponent(v._no) + '&area=all' + (kalktiMi(v) ? '&tab=archive&advertisement_status=suspended' : '');
  }
  function satir(v) {
    var roz = [];
    if (v._fd) roz.push('<span class="il-rozet ' + (v._fd.oran < 0 ? 'kirmizi' : 'gri') + '" title="' + tl(v._fd.ilk) + ' → ' + tl(v._fd.son) + '">' + (v._fd.oran < 0 ? '↓' : '↑') + ' %' + Math.abs(v._fd.oran).toLocaleString('tr-TR', { maximumFractionDigits: 1 }) + ' fiyat</span>');
    var dg = turOf(v) === 'fsbo' ? (takipDiger[String(v.id)] || []) : [];
    if (dg.length) roz.push('<span class="il-rozet mor" title="' + Z.esc(dg.map(function (t) { return t.ad + ' (' + durumBilgi(t.durum)[1] + ')'; }).join(', ')) + '">Takipte: ' + Z.esc(dg[0].ad) + (dg.length > 1 ? ' +' + (dg.length - 1) : '') + '</span>');
    if (kalktiMi(v)) roz.push('<span class="il-rozet kirmizi">Yayından kalktı' + (v.yayindan_kalkis_tarihi ? ' · ' + Z.esc(String(v.yayindan_kalkis_tarihi).slice(0, 10)) : '') + '</span>');
    if (v._gun !== null && v._gun <= 3) roz.push('<span class="il-rozet yesil">Yeni</span>');
    if (v.site_icerisinde && evet(v.site_icerisinde)) roz.push('<span class="il-rozet">Site içi</span>');
    if (v.esyali && evet(v.esyali)) roz.push('<span class="il-rozet">Eşyalı</span>');
    if (v.ilan_kaynagi) roz.push('<span class="il-rozet gri">' + Z.esc(String(v.ilan_kaynagi).replace(/\.com$/i, '')) + '</span>');
    var kim = turOf(v) === 'startkey' ? [v.ofis, Z.isimAyikla(v.talep_eden_danisan)].filter(Boolean).join(' · ') : Z.isimAyikla(v.talep_eden_danisan);
    return '<article class="il-kart" data-id="' + Z.esc(v.id) + '" tabindex="0" role="button" aria-label="' + Z.esc(baslik(v) + ', ' + yer(v)) + '">' +
      (v._foto ? '<div class="il-foto"><img loading="lazy" referrerpolicy="no-referrer" src="' + Z.esc(v._foto) + '" alt="" onerror="this.parentNode.classList.add(\'il-yok\');this.remove()">' + (v._fotoSayi > 1 ? '<span class="il-fsay">' + v._fotoSayi + '</span>' : '') + '</div>' : FOTO_YOK) +
      '<div class="il-ic"><div class="il-bas">' + Z.esc(baslik(v)) + '</div>' +
      '<div class="il-yer">' + Z.esc(yer(v)) + '</div>' +
      '<div class="il-fiyat">' + tl(v._fiyat) + (v._birim ? ' <small>' + tl(v._birim) + '/m²</small>' : '') + '</div>' +
      '<div class="il-alt">' + Z.esc([v._m2 ? v._m2 + ' m²' : '', v.kat ? v.kat + (/kat/i.test(v.kat) ? '' : '. kat') : '', v.bina_yasi !== null && v.bina_yasi !== undefined && v.bina_yasi !== '' ? v.bina_yasi + ' yaş' : '', v._gun !== null ? v._gun + ' gündür yayında' : ''].filter(Boolean).join(' · ')) + '</div>' +
      (kim ? '<div class="il-alt">' + Z.esc(kim) + '</div>' : '') +
      (CFG.mod === 'takip' && v.takip ? sonAramaHtml(v.takip) : '') +
      (roz.length ? '<div>' + roz.join('') + '</div>' : '') + '</div>' +
      '<div class="il-yan">' + (turOf(v) === 'fsbo' ? takipDugme(v) : Z.yildizHtml('ilan', v.id)) + '</div></article>';
  }
  function sonAramaHtml(t) {
    var n = (t.notlar || []); var son = n[n.length - 1];
    var ek = t.tekrar_ara ? '<div class="il-alt">Tekrar ara: ' + gunYaz(t.tekrar_ara) + '</div>' : '';
    if (!son) return '<div class="il-alt">Henüz görüşme kaydı yok</div>' + ek;
    return '<div class="il-son-arama">Son arama ' + gunYaz(son.tarih) + (son.notu ? ' · ' + Z.esc(son.notu) : '') + (n.length > 1 ? ' <span>(' + n.length + ' kayıt)</span>' : '') + '</div>' + ek;
  }
  function takipDugme(v) {
    var t = takipBenim[String(v.id)];
    if (!t) return '<button class="il-takip" data-takip="' + Z.esc(v.id) + '">+ Takibe al</button>';
    var d = asamaBilgi(t.asama) || durumBilgi(t.durum);
    return '<button class="il-takip on" data-takip="' + Z.esc(v.id) + '" style="--d:' + d[2] + '" title="Takibi aç">' + d[1] + '</button>';
  }
  function sonNot(t) { var n = (t && t.notlar) || []; return n[n.length - 1] || null; }
  function kisaTarih(t) { var m = String(t || '').match(/^(\d{4})-(\d{2})-(\d{2})/); return m ? m[3] + '.' + m[2] + '.' + m[1] : ''; }
  function takipAracCiz() {
    var g = $('durumBar'); if (!g || $('tsSira')) return;
    g.className = 'kutu il-tarac';
    g.innerHTML = '<div class="segment" role="group" aria-label="Görünüm"><button data-gor="kart">Kart</button><button data-gor="liste">Liste</button></div>' +
      '<label>Sırala<select id="tsSira"><option value="son">Son görüşme</option><option value="tekrar">Tekrar ara tarihi</option><option value="eklenme">Takibe alınma</option></select></label>' +
      '<label>Aşama<select id="tsAsama"></select></label>' +
      '<label class="genis">Ara<input id="tsAra" type="search" placeholder="mahalle, not…"></label>';
    g.querySelectorAll('[data-gor]').forEach(function (b) { b.onclick = function () { TS.gor = b.getAttribute('data-gor'); try { localStorage.setItem('zr_takip_gor', TS.gor); } catch (e) {} ciz(); }; });
    $('tsSira').onchange = function () { TS.sira = this.value; ciz(); };
    $('tsAsama').onchange = function () { TS.asama = this.value; ciz(); };
    var t; $('tsAra').oninput = function () { var v = this.value; clearTimeout(t); t = setTimeout(function () { TS.ara = v; ciz(); }, 200); };
  }
  function takipAsamaSecenek() {
    var say = {}; takipListe.forEach(function (v) { var a = v.takip.asama || '-'; say[a] = (say[a] || 0) + 1; });
    $('tsAsama').innerHTML = '<option value="">Tümü (' + takipListe.length + ')</option>' +
      ASAMALAR.map(function (a) { return '<option value="' + a[0] + '"' + (TS.asama === a[0] ? ' selected' : '') + '>' + a[1] + ' (' + (say[a[0]] || 0) + ')</option>'; }).join('') +
      '<option value="-"' + (TS.asama === '-' ? ' selected' : '') + '>Aşama yok (' + (say['-'] || 0) + ')</option>';
  }
  function takipTablo() {
    takipAracCiz(); takipAsamaSecenek();
    $('durumBar').querySelectorAll('[data-gor]').forEach(function (b) { b.classList.toggle('aktif', b.getAttribute('data-gor') === TS.gor); b.setAttribute('aria-pressed', b.getAttribute('data-gor') === TS.gor ? 'true' : 'false'); });
    var q = Z.norm(TS.ara || '');
    var l = takipListe.filter(function (v) {
      var a = v.takip.asama || '-';
      if (TS.asama && a !== TS.asama) return false;
      if (q) { var n = sonNot(v.takip); if (Z.norm([yer(v), baslik(v), (v.takip.notlar || []).map(function (x) { return x.notu || ''; }).join(' ')].join(' ')).indexOf(q) < 0) return false; }
      return true;
    });
    var anahtar = {
      son: function (v) { var n = sonNot(v.takip); return n ? n.tarih + '#' + String(n.id).padStart(9, '0') : ''; },
      tekrar: function (v) { return v.takip.tekrar_ara || ''; },
      eklenme: function (v) { return v.takip.eklenme || ''; }
    }[TS.sira];
    l.sort(function (a, b) {
      var x = anahtar(a), y = anahtar(b);
      if (TS.sira === 'tekrar') { if (!x) return 1; if (!y) return -1; return x.localeCompare(y); }
      return y.localeCompare(x);
    });
    $('sayac').textContent = l.length + ' ilan';
    if (!takipListe.length) return '<div class="kutu bos">Takip ettiğin FSBO ilanı yok. “Tüm ilanlar” sekmesindeki “+ Takibe al” düğmesiyle ekleyebilirsin.</div>';
    if (!l.length) return '<div class="kutu bos">Bu filtreyle ilan yok.</div>';
    if (TS.gor === 'kart') return l.map(satir).join('');
    return '<div class="kutu tablo-kap"><table class="zr takip-t"><thead><tr><th>Son görüşme</th><th>İlan</th><th class="sag">İlan fiyatı (TL)</th><th>Arama</th><th>Aşama</th><th>Not</th><th>Tekrar ara</th></tr></thead><tbody>' +
      l.map(function (v) {
        var t = v.takip, n = sonNot(t), a = asamaBilgi(t.asama);
        return '<tr class="satir" data-id="' + Z.esc(v.id) + '" tabindex="0">' +
          '<td class="nw" data-l="Son görüşme">' + (n ? kisaTarih(n.tarih) : '—') + '</td>' +
          '<td class="t-ilan"><b>' + Z.esc(yer(v)) + '</b><div class="il-alt">' + Z.esc(baslik(v)) + (kalktiMi(v) ? ' · <span style="color:#B4365F">yayından kalktı</span>' : '') + '</div></td>' +
          '<td class="sayi" data-l="İlan fiyatı">' + (v._fiyat ? Math.round(v._fiyat).toLocaleString('tr-TR') : '—') + '</td>' +
          '<td class="nw" data-l="Arama">' + (n ? durumBilgi(n.durum)[1] : 'Aranmadı') + '</td>' +
          '<td class="nw t-asama" data-l="Aşama">' + (a ? '<b>' + a[1] + '</b>' : '—') + '</td>' +
          '<td class="t-not" data-l="Not">' + Z.esc(n && n.notu ? n.notu : '') + '</td>' +
          '<td class="nw" data-l="Tekrar ara">' + (t.tekrar_ara ? kisaTarih(t.tekrar_ara) : '—') + '</td></tr>';
      }).join('') + '</tbody></table></div>';
  }
  function durumBarCiz() {
    var g = $('durumBar'); if (!g) return;
    var say = {}; takipListe.forEach(function (v) { say[v.takip.durum] = (say[v.takip.durum] || 0) + 1; });
    g.innerHTML = '<button class="cip' + (!durumF ? ' on' : '') + '" data-d="">Tümü · ' + takipListe.length + '</button>' +
      DURUMLAR.filter(function (d) { return say[d[0]]; }).map(function (d) { return '<button class="cip' + (durumF === d[0] ? ' on' : '') + '" data-d="' + d[0] + '">' + d[1] + ' · ' + say[d[0]] + '</button>'; }).join('');
    g.querySelectorAll('[data-d]').forEach(function (b) { b.onclick = function () { durumF = b.getAttribute('data-d'); ciz(); }; });
  }
  function ciz() {
    if (CFG.mod === 'takip') {
      $('liste').innerHTML = takipTablo();
      return;
    }
    var l = liste();
    $('sayac').textContent = l.length + ' ilan' + (F.ilce ? ' · ' + F.ilce : ' · ' + etkinIlceler().join(', '));
    if (!l.length) { $('liste').innerHTML = '<div class="kutu bos">Bu filtrelerle ilan bulunamadı.</div>'; return; }
    $('liste').innerHTML = l.slice(0, goster).map(satir).join('') +
      (l.length > goster ? '<button class="btn il-daha" id="daha">Daha fazla göster (' + (l.length - goster) + ')</button>' : '');
    if ($('daha')) $('daha').onclick = function () { goster += 60; ciz(); };
  }
  document.addEventListener('click', function (e) {
    if (!e.target.closest || e.target.closest('.yildiz, a, button')) return;
    var k = e.target.closest('.il-kart, tr.satir[data-id]');
    if (k) location.hash = 'ilan-' + k.getAttribute('data-id');
  });
  document.addEventListener('keydown', function (e) {
    var k = e.target.closest && e.target.closest('.il-kart, tr.satir[data-id]');
    if (k && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); location.hash = 'ilan-' + k.getAttribute('data-id'); }
  });

  /* ── detay katmanı ── */
  function digerHtml(v) {
    var dg = takipDiger[String(v.id)] || [];
    return dg.length ? '<div class="il-diger"><b>Bu ilanı takip eden diğer danışmanlar</b>' + dg.map(function (x) {
      return '<div>' + Z.esc(x.ad) + ' · <span style="color:' + durumBilgi(x.durum)[2] + ';font-weight:600">' + durumBilgi(x.durum)[1] + '</span>' + (x.son_temas ? ' · ' + Z.esc(Z.zamanYaz(x.son_temas)) : '') + '</div>';
    }).join('') + '</div>' : '';
  }
  function takipDetayDugme(v) {
    var t = takipBenim[String(v.id)];
    if (!t) return '<button class="btn il-takip-al" id="tAl">+ Takibe al</button>';
    var d = asamaBilgi(t.asama) || durumBilgi(t.durum);
    if (CFG.mod === 'takip') return '<span class="il-takipte" style="--d:' + d[2] + '">Takipte · ' + d[1] + '</span>';
    return '<a class="il-takipte" style="--d:' + d[2] + '" href="' + Z.KOK + 'takip/#ilan-' + Z.esc(v.id) + '">Takipte · ' + d[1] + ' → takip listesi</a>';
  }
  function gunYaz(t) { var m = String(t || '').match(/^(\d{4})-(\d{2})-(\d{2})/); return m ? m[3] + '.' + m[2] + '.' + m[1] : ''; }
  function bugun() { var d = new Date(); return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }
  function takipBlok(v) {
    var t = takipBenim[String(v.id)], notlar = t.notlar || [];
    return '<div class="il-blok"><h3>Takip</h3>' +
      '<div class="il-tform">' +
      '<label class="il-not-alan">Aşama<select id="tAsama"><option value="">— Henüz yok —</option>' + ASAMALAR.map(function (a) { return '<option value="' + a[0] + '"' + (t.asama === a[0] ? ' selected' : '') + '>' + a[1] + '</option>'; }).join('') + '</select></label>' +
      '<label class="il-not-alan">Tekrar ara (isteğe bağlı)<input type="date" id="tTekrar" value="' + Z.esc(t.tekrar_ara || '') + '" min="' + bugun() + '"></label></div>' +
      '<div class="il-takvim" id="tTakvim"></div>' +
      '<details class="il-yeni-kayit"' + (notlar.length ? '' : ' open') + '><summary>+ Görüşme notu ekle</summary>' +
      '<label class="il-not-alan">Görüşme tarihi<input type="date" id="tTarih" value="' + bugun() + '" max="' + bugun() + '"></label>' +
      '<div class="il-not-alan">Arama sonucu<div class="il-durumlar" role="radiogroup" aria-label="Arama sonucu">' + ARAMALAR.slice(1).map(function (d) {
        return '<label style="--d:' + d[2] + '"><input type="radio" name="tDurum" value="' + d[0] + '"><span>' + d[1] + '</span></label>';
      }).join('') + '</div></div>' +
      '<label class="il-not-alan">Not<textarea id="tNot" rows="2" placeholder="örn. eşiyle konuşup dönecek"></textarea></label></details>' +
      '<div class="il-linkler"><button class="btn ana" id="tEkle">Kaydet</button><button class="btn" id="tSil">Takipten çıkar</button></div>' +
      '<h3 style="margin-top:16px">Görüşme geçmişi</h3>' +
      (notlar.length ? '<ol class="il-gecmis">' + notlar.slice().reverse().map(function (n) {
        var d = durumBilgi(n.durum);
        return '<li><span class="il-g-tarih">' + gunYaz(n.tarih) + '</span><span class="il-g-durum" style="--d:' + d[2] + '">' + d[1] + '</span>' +
          '<span class="il-g-not">' + Z.esc(n.notu || '') + '</span><button class="il-g-sil" data-not="' + n.id + '" aria-label="Bu kaydı sil">×</button></li>';
      }).join('') + '</ol>' : '<div class="il-alt">Henüz görüşme kaydı yok.</div>') +
      digerHtml(v) + '</div>';
  }
  function takvimLinkleri(v, tarih) {
    var m = String(tarih || '').match(/^(\d{4})-(\d{2})-(\d{2})$/); if (!m) return '';
    var g1 = m[1] + m[2] + m[3], son = new Date(+m[1], +m[2] - 1, +m[3] + 1);
    var g2 = son.getFullYear() + String(son.getMonth() + 1).padStart(2, '0') + String(son.getDate()).padStart(2, '0');
    var bas = 'FSBO ara: ' + yer(v) + ' · ' + baslik(v), link = Z.KOK + 'takip/#ilan-' + v.id;
    var g = 'https://calendar.google.com/calendar/render?action=TEMPLATE&text=' + encodeURIComponent(bas) + '&dates=' + g1 + '/' + g2 + '&details=' + encodeURIComponent(link);
    return '<span>Takvime ekle:</span> <button class="link-btn" type="button" id="tIcs">Telefon / Outlook</button> · <a href="' + Z.esc(g) + '" target="_blank" rel="noopener">Google Takvim</a>';
  }
  function icsIndir(v, tarih) {
    var m = String(tarih || '').match(/^(\d{4})-(\d{2})-(\d{2})$/); if (!m) return;
    var son = new Date(+m[1], +m[2] - 1, +m[3] + 1);
    var g2 = son.getFullYear() + String(son.getMonth() + 1).padStart(2, '0') + String(son.getDate()).padStart(2, '0');
    var temiz = function (x) { return String(x).replace(/[\\;,]/g, function (c) { return '\\' + c; }).replace(/\n/g, ' '); };
    var ics = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Zeta Radar//TR', 'BEGIN:VEVENT',
      'UID:zr-' + v.id + '-' + m[1] + m[2] + m[3] + '@zetaradar.com', 'DTSTAMP:' + new Date().toISOString().replace(/[-:]/g, '').slice(0, 15) + 'Z',
      'DTSTART;VALUE=DATE:' + m[1] + m[2] + m[3], 'DTEND;VALUE=DATE:' + g2,
      'SUMMARY:' + temiz('FSBO ara: ' + yer(v) + ' · ' + baslik(v)),
      'DESCRIPTION:' + temiz(Z.KOK + 'takip/#ilan-' + v.id),
      'BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:' + temiz('FSBO ara: ' + yer(v)), 'TRIGGER:PT9H', 'END:VALARM',
      'END:VEVENT', 'END:VCALENDAR'].join('\r\n');
    var a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([ics], { type: 'text/calendar;charset=utf-8' }));
    a.download = 'zeta-radar-ara-' + m[3] + '-' + m[2] + '.ics';
    document.body.appendChild(a); a.click(); setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  }
  function takipGuncelle(v, data) {
    takipBenim[String(v.id)] = data;
    takipListe.forEach(function (x) { if (String(x.id) === String(v.id)) x.takip = data; });
    takipListe.sort(function (a, b) { return String(b.takip.son_temas || b.takip.eklenme).localeCompare(String(a.takip.son_temas || a.takip.eklenme)); });
  }
  function takipKaydet(v, durum, not) {
    return Z.sb.rpc('zr_fsbo_takip_kaydet', { p_id: String(v.id), p_durum: durum, p_not: not || '' }).then(function (r) {
      if (r.error) { Z.bildir('Kaydedilemedi: ' + r.error.message); return false; }
      var yeni = !takipBenim[String(v.id)];
      r.data.notlar = (takipBenim[String(v.id)] || {}).notlar || [];
      takipBenim[String(v.id)] = r.data; v.takip = r.data;
      if (yeni) { takipListe.unshift(v); Z.takipSayYaz(takipListe.length); sekmeSay(); } else takipListe.forEach(function (x) { if (String(x.id) === String(v.id)) x.takip = r.data; });
      Z.bildir(yeni ? 'Takibe alındı' : 'Takip güncellendi');
      return true;
    });
  }
  function takipBagla(v) {
    if ($('tAl')) $('tAl').onclick = function () { this.disabled = true; takipKaydet(v, 'aranmadi', '').then(function () { ciz(); hashKontrolYenile(); }); };
    var takvimCiz = function () { var k = $('tTakvim'); if (!k) return; k.innerHTML = takvimLinkleri(v, $('tTekrar').value); if ($('tIcs')) $('tIcs').onclick = function () { icsIndir(v, $('tTekrar').value); }; };
    if ($('tTekrar')) { $('tTekrar').onchange = takvimCiz; takvimCiz(); }
    if ($('tEkle')) $('tEkle').onclick = function () {
      var btn = this, d = (document.querySelector('input[name=tDurum]:checked') || {}).value || '';
      var not = $('tNot') ? $('tNot').value : '';
      btn.disabled = true; btn.textContent = 'Kaydediliyor…';
      Z.sb.rpc('zr_fsbo_takip_guncelle', { p_id: String(v.id), p_tarih: $('tTarih').value || null, p_arama: d, p_not: not, p_asama: $('tAsama').value, p_tekrar: $('tTekrar').value || null }).then(function (r) {
        if (r.error) { btn.disabled = false; btn.textContent = 'Kaydet'; Z.bildir('Kaydedilemedi: ' + r.error.message); return; }
        takipGuncelle(v, r.data); Z.bildir('Kaydedildi'); ciz(); hashKontrolYenile();
      });
    };
    document.querySelectorAll('.il-g-sil').forEach(function (b) {
      b.onclick = function () {
        if (!confirm('Bu görüşme kaydı silinsin mi?')) return;
        Z.sb.rpc('zr_fsbo_not_sil', { p_not_id: +b.getAttribute('data-not') }).then(function (r) {
          if (r.error) { Z.bildir('Silinemedi: ' + r.error.message); return; }
          takipGuncelle(v, r.data); ciz(); hashKontrolYenile();
        });
      };
    });
    if ($('tSil')) $('tSil').onclick = function () {
      if (!confirm('Takipten çıkarılsın mı? Görüşme geçmişi de silinir.')) return;
      Z.sb.rpc('zr_fsbo_takip_sil', { p_id: String(v.id) }).then(function (r) {
        if (r.error) { Z.bildir('Çıkarılamadı: ' + r.error.message); return; }
        delete takipBenim[String(v.id)]; takipListe = takipListe.filter(function (x) { return String(x.id) !== String(v.id); });
        Z.takipSayYaz(takipListe.length); sekmeSay();
        Z.bildir('Takipten çıkarıldı'); ciz(); location.hash = '';
      });
    };
  }
  var revyOnbellek = {};
  function telLink(t) {
    var d = String(t).replace(/\D/g, ''); var on = d.slice(-10);
    var cep = on.charAt(0) === '5';
    return '<span class="il-tel"><a href="tel:+90' + on + '">' + Z.esc('0' + on.slice(0, 3) + ' ' + on.slice(3, 6) + ' ' + on.slice(6, 8) + ' ' + on.slice(8)) + '</a>' +
      (cep ? ' <a class="il-wa" href="https://wa.me/90' + on + '" target="zr_ilan">WhatsApp</a>' : '') + '</span>';
  }
  function revyDetayYukle(v) {
    var id = String(v.id);
    var ciz2 = function (d) {
      var kap = $('kRevy'); if (!kap || !$('katman')) return;
      if (!d || d.hata) {
        kap.innerHTML = '<div class="il-blok il-not">' + (d && d.hata === "revy'de bulunamadı" ? 'Bu ilan Revy\'de bulunamadı (Revy bazen 2–3 gün geriden gelir; tekrar denenecek).' :
          'Revy bilgileri (fotoğraf, ' + (turOf(v) === 'fsbo' ? 'mülk sahibi' : 'danışman') + ' telefonu, açıklama, tarihçe) henüz okunmadı. Her gün sabah ve öğlen otomatik okunuyor.') + '</div>';
        var g0 = $('kGaleri'); if (g0 && !v._foto) g0.innerHTML = '<span>Fotoğraf henüz yok</span>';
        return;
      }
      if (d.revy_uuid) { var rl = document.querySelector('.il-linkler a[href*="revy.com.tr"]'); if (rl) rl.href = 'https://revy.com.tr/app/portfoy/detay/' + encodeURIComponent(d.revy_uuid); }
      var g = $('kGaleri');
      if (g) g.innerHTML = (d.fotolar || []).length ? d.fotolar.map(function (u) { return '<img loading="lazy" referrerpolicy="no-referrer" src="' + Z.esc(u) + '" alt="" data-buyut="' + Z.esc(u) + '">'; }).join('') : '<span>Fotoğraf yok</span>';
      var tc = d.tarihce || {}, chip = [];
      (tc.fiyat || []).forEach(function (f) { chip.push('<span class="tc">' + Z.esc(f.tarih) + ' · ' + Z.esc(f.eski) + ' → <b>' + Z.esc(f.yeni) + ' TL</b></span>'); });
      (tc.durum || []).forEach(function (x) { chip.push('<span class="tc">' + Z.esc(x.tarih) + ' · ' + Z.esc(x.durum) + '</span>'); });
      var detay = d.detay || {}, grup = d.gruplar || {};
      var kisi = turOf(v) === 'fsbo' ? 'Mülk sahibi' : 'Danışman';
      kap.innerHTML =
        '<div class="il-blok"><h3>' + kisi + ' iletişim</h3>' +
          '<div class="il-iletisim"><b>' + Z.esc(d.sahip || Z.isimAyikla(v.talep_eden_danisan) || '-') + '</b>' + (d.ofis ? '<span class="il-alt">' + Z.esc(d.ofis) + '</span>' : '') +
          ((d.telefonlar || []).length ? '<div class="il-tellar">' + d.telefonlar.map(telLink).join('') + '</div>' : '<span class="il-alt">Telefon bilgisi yok</span>') + '</div></div>' +
        (Object.keys(detay).length ? '<div class="il-blok"><h3>Revy ilan detayları</h3><div class="il-ptablo">' + Object.keys(detay).map(function (k2) { return '<div><span>' + Z.esc(k2) + '</span><b>' + Z.esc(detay[k2]) + '</b></div>'; }).join('') + '</div>' +
          ((d.ozellikler || []).length ? '<div class="il-ozl">' + d.ozellikler.map(function (o) { return '<span>' + Z.esc(o) + '</span>'; }).join('') + '</div>' : '') + '</div>' : '') +
        (d.aciklama ? '<div class="il-blok"><h3>Açıklama</h3><div class="il-aciklama">' + Z.esc(d.aciklama) + '</div>' +
          (Object.keys(grup).length ? '<details class="il-gruplar"><summary>Tüm özellikler</summary>' + Object.keys(grup).map(function (k2) { return '<div><b>' + Z.esc(k2) + ':</b> ' + Z.esc(grup[k2].join(', ')) + '</div>'; }).join('') + '</details>' : '') + '</div>' : '') +
        (chip.length || tc.sahip ? '<div class="il-blok"><h3>Tarihçe</h3><div class="tcler">' + chip.join('') + '</div>' + (tc.sahip ? '<div class="il-alt" style="margin-top:6px">İlan sahibi değişimi: ' + Z.esc(tc.sahip) + '</div>' : '') + '</div>' : '') +
        '<div class="dipnot" style="margin:0 12px 12px">Revy\'den okunma: ' + Z.esc(Z.zamanYaz(d.okunma)) + (d.ilan_gun ? ' · Revy\'de ' + d.ilan_gun + ' gündür yayında' : '') + '</div>';
    };
    if (revyOnbellek[id] !== undefined) { ciz2(revyOnbellek[id]); return; }
    Z.sb.rpc('zr_ilan_detay_getir', { p_id: id }).then(function (r) { revyOnbellek[id] = r.error ? null : r.data; ciz2(revyOnbellek[id]); });
  }
  document.addEventListener('click', function (e) {
    var im = e.target.closest && e.target.closest('[data-buyut]');
    if (!im) return;
    var b = document.createElement('div'); b.className = 'il-buyuk'; b.setAttribute('role', 'dialog'); b.setAttribute('aria-label', 'Fotoğraf');
    b.innerHTML = '<img referrerpolicy="no-referrer" src="' + Z.esc(im.getAttribute('data-buyut')) + '" alt="">';
    b.onclick = function () { b.remove(); };
    document.body.appendChild(b);
  });
  function hashKontrolYenile() { var e = $('katman'); if (e) { var y = window.scrollY; e.remove(); hashKontrol(); } }
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('.il-takip');
    if (!b) return;
    e.stopPropagation();
    var id = b.getAttribute('data-takip');
    if (takipBenim[id]) { location.href = CFG.mod === 'takip' ? '#ilan-' + id : Z.KOK + 'takip/#ilan-' + id; return; }
    var v = tumu.find(function (x) { return String(x.id) === id; }) || takipListe.find(function (x) { return String(x.id) === id; });
    if (!v) return;
    b.disabled = true;
    takipKaydet(v, 'aranmadi', '').then(function () { ciz(); });
  }, true);
  function hashKontrol() {
    var m = location.hash.match(/^#ilan-(.+)$/);
    var eski = $('katman');
    if (!m) { if (eski) { eski.remove(); document.body.style.overflow = ''; } return; }
    var v = tumu.find(function (x) { return String(x.id) === m[1]; }) || takipListe.find(function (x) { return String(x.id) === m[1]; });
    if (!v) return;
    if (eski) eski.remove();
    var satirlar = [
      ['Fiyat', tl(v._fiyat)], ['m² fiyatı', v._birim ? tl(v._birim) : ''], ['İşlem', v._islem !== 'Belirsiz' ? v._islem + (v._islemRevy ? ' (Revy’de “' + v._islemRevy + '” yazıyor, fiyata göre düzeltildi)' : '') : ''],
      ['Emlak tipi', v.mulk_turu || v.mulk_tipi], ['Oda', v.oda_sayisi], ['m²', v._m2 ? v._m2 + ' m²' : ''],
      ['Bulunduğu kat', v.kat], ['Bina yaşı', v.bina_yasi], ['Site içinde', v.site_icerisinde], ['Eşyalı', v.esyali],
      ['Kullanım durumu', v.kullanim_durumu], ['İlan tarihi', v.ilan_tarihi], ['Yayında', v._gun !== null ? v._gun + ' gün' : ''],
      ['İlan kaynağı', v.ilan_kaynagi], ['İlan no', v._no], [turOf(v) === 'startkey' ? 'Ofis' : '', turOf(v) === 'startkey' ? v.ofis : ''],
      ['Durum', kalktiMi(v) ? 'Yayından kalktı' + (v.yayindan_kalkis_tarihi ? ' (' + String(v.yayindan_kalkis_tarihi).slice(0, 10) + ')' : '') : ''],
      [turOf(v) === 'startkey' ? 'Danışman' : 'İlan sahibi', Z.isimAyikla(v.talep_eden_danisan)], ['Son görülme', v.guncelleme_tarihi ? Z.zamanYaz(v.guncelleme_tarihi) : '']
    ].filter(function (s) { return s[0] && s[1] !== null && s[1] !== undefined && String(s[1]).trim() !== ''; });
    var k = document.createElement('div'); k.className = 'il-katman'; k.id = 'katman';
    k.setAttribute('role', 'dialog'); k.setAttribute('aria-modal', 'true'); k.setAttribute('aria-label', baslik(v));
    k.innerHTML = '<div class="il-kbas"><button id="kGeri" aria-label="Listeye dön"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg></button><div>' + Z.esc(baslik(v)) + '</div></div>' +
      '<div class="il-ic2">' +
      '<div class="il-galeri" id="kGaleri">' + (v._foto ? '<img referrerpolicy="no-referrer" src="' + Z.esc(v._foto) + '" alt="">' : '<span>' + (v._detayVar ? 'Fotoğraf yok' : 'Yükleniyor…') + '</span>') + '</div>' +
      '<div class="il-blok"><div class="il-dbas">' + Z.esc(baslik(v)) + '</div><div class="il-yer">' + Z.esc(yer(v)) + '</div>' +
      '<div class="il-dfiyat">' + tl(v._fiyat) + '</div>' +
      '<div class="il-linkler">' + (v.ilan_linki && !kalktiMi(v) ? '<a class="btn ana" href="' + Z.esc(v.ilan_linki) + '" target="zr_ilan">Portalda aç ↗</a>' : '') +
      (revyUrl(v) ? '<a class="btn' + (kalktiMi(v) ? ' ana' : '') + '" href="' + Z.esc(revyUrl(v)) + '" target="zr_ilan">Revy\'de aç ↗</a>' : '') +
      (turOf(v) === 'fsbo' ? takipDetayDugme(v) : Z.yildizHtml('ilan', v.id, 'Favori')) + '</div>' +
      (turOf(v) === 'fsbo' && !takipBenim[String(v.id)] ? digerHtml(v) : '') + '</div>' +
      (turOf(v) === 'fsbo' && takipBenim[String(v.id)] && CFG.mod === 'takip' ? takipBlok(v) : '') +
      '<div class="il-blok"><h3>İlan detayları</h3><div class="il-ptablo">' +
      satirlar.map(function (s) { return '<div><span>' + Z.esc(s[0]) + '</span><b>' + Z.esc(s[1]) + '</b></div>'; }).join('') + '</div></div>' +
      '<div id="kRevy"></div>' +
      '</div>';
    document.body.appendChild(k); document.body.style.overflow = 'hidden';
    if (turOf(v) === 'fsbo') takipBagla(v);
    revyDetayYukle(v);
    $('kGeri').onclick = function () { history.length > 1 ? history.back() : (location.hash = ''); };
    $('kGeri').focus();
  }
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && $('katman')) $('kGeri').click(); });
})();

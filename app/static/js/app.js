// ข้อความบนหน้าเว็บไซต์ภาษาอังกฤษ: คำแปลมาจาก app/i18n.py (window.STA_TEXT) ถ้าไม่มีใช้ข้อความไทย
window.staText = (text, values = {}) => ((window.STA_TEXT || {})[text] || text).replace(/\{(\w+)\}/g, (m, k) => (k in values ? values[k] : m));

(function () {
  const T = window.staText;
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content;

  function toast(msg) {
    const el = document.getElementById('appToast');
    document.getElementById('appToastBody').textContent = msg;
    bootstrap.Toast.getOrCreateInstance(el, { delay: 2500 }).show();
  }
  window.appToast = toast;

  // ---------- กล่องแจ้งเตือน/ยืนยันของเว็บ ใช้แทน alert() และ confirm() ของเบราว์เซอร์ ----------
  const DANGER = /ลบ|ล้าง|สละสิทธิ์|ถอน|ยกเลิก|ตัดจำหน่าย|สิ้นสุด|กู้คืนไม่ได้|ย้อนกลับ|ใช้ไม่ได้|เรียกคืนเองไม่ได้/;

  function openDialog(msg, { ok = T('ยืนยัน'), cancel = null, tone = 'ask' } = {}) {
    // ประโยคแรก (ถึงเครื่องหมาย ?) เป็นหัวข้อ ที่เหลือเป็นคำอธิบาย
    const cut = msg.search(/\?(\s|$)/);
    const title = cut > 0 ? msg.slice(0, cut + 1) : msg;
    const rest = cut > 0 ? msg.slice(cut + 1).trim() : '';
    const icon = { ask: 'question-lg', danger: 'exclamation-lg', info: 'info-lg' }[tone];
    const dlg = document.createElement('dialog');
    dlg.className = `app-dialog app-dialog-sm is-${tone}`;
    dlg.setAttribute('aria-labelledby', 'appDlgTitle');
    dlg.innerHTML = `<form method="dialog"><div class="dlg-ico"><i class="bi bi-${icon}"></i></div>
      <h1 class="dlg-title" id="appDlgTitle"></h1><p class="dlg-text"></p>
      <div class="dlg-actions"><button class="btn btn-light btn-pill" value="cancel"></button>
      <button class="btn btn-pill ${tone === 'danger' ? 'btn-danger' : 'btn-sta'}" value="ok"></button></div></form>`;
    dlg.querySelector('.dlg-title').textContent = title;
    const text = dlg.querySelector('.dlg-text');
    if (rest) text.textContent = rest; else text.remove();
    const [no, yes] = dlg.querySelectorAll('button');
    yes.textContent = ok;
    if (cancel) no.textContent = cancel; else no.remove();
    (tone === 'danger' && cancel ? no : yes).autofocus = true;
    document.body.append(dlg);
    return new Promise((resolve) => {
      dlg.addEventListener('close', () => { resolve(dlg.returnValue === 'ok'); dlg.remove(); });
      dlg.showModal();
    });
  }
  const appConfirm = (msg, opts) => openDialog(msg, { cancel: T('ยกเลิก'), tone: DANGER.test(msg) ? 'danger' : 'ask', ...opts });
  const appAlert = (msg) => openDialog(msg, { ok: T('ตกลง'), tone: 'info' });
  window.appConfirm = appConfirm;
  window.appAlert = appAlert;
  document.addEventListener('click', (e) => { e.target.closest('[data-dialog-close]')?.closest('dialog')?.close(); });

  // ปฏิทิน: กดที่วันเพื่อดูรายการของวันนั้น
  const calDay = document.getElementById('calDay');
  if (calDay) {
    document.addEventListener('click', (e) => {
      const d = e.target.closest('[data-cal-day]');
      if (!d) return;
      calDay.querySelector('[data-cal-body]').replaceChildren(document.querySelector(`[data-cal-tpl="${d.dataset.calDay}"]`).content.cloneNode(true));
      calDay.showModal();
    });
    if (!('closedBy' in HTMLDialogElement.prototype)) { // Safari: กดนอกกล่องเพื่อปิด
      const outside = (e) => { const r = calDay.getBoundingClientRect(); return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom; };
      let down = false;
      calDay.addEventListener('pointerdown', (e) => { down = outside(e); });
      calDay.addEventListener('pointerup', (e) => { if (down && outside(e)) calDay.close(); });
    }
  }

  // ข้อความเตือนช่องที่กรอกไม่ครบ/ไม่ถูกต้อง แสดงใต้ช่อง แทนกล่องของเบราว์เซอร์
  let firstBad = null;
  const badText = (el) => {
    const v = el.validity;
    if (v.customError) return el.validationMessage;
    if (v.valueMissing) {
      if (el.type === 'checkbox') return T('กรุณาทำเครื่องหมายในช่องนี้');
      if (el.type === 'file') return T('กรุณาเลือกไฟล์');
      return el.type === 'radio' || el.tagName === 'SELECT' ? T('กรุณาเลือกคำตอบ') : T('กรุณากรอกช่องนี้');
    }
    if (v.typeMismatch) return el.type === 'email' ? T('รูปแบบอีเมลไม่ถูกต้อง') : T('รูปแบบลิงก์ไม่ถูกต้อง');
    if (v.rangeUnderflow) return T('ค่าต้องไม่น้อยกว่า {n}', { n: el.min });
    if (v.rangeOverflow) return T('ค่าต้องไม่เกิน {n}', { n: el.max });
    if (v.tooShort) return T('ต้องยาวอย่างน้อย {n} ตัวอักษร', { n: el.minLength });
    return el.title || T('ข้อมูลไม่ถูกต้อง');
  };
  const clearBad = (el) => {
    const group = el.type === 'radio' && el.form ? [...el.form.querySelectorAll(`input[type=radio][name="${CSS.escape(el.name)}"]`)] : [el];
    group.forEach((x) => { x.classList.remove('is-invalid'); x.removeAttribute('aria-invalid'); document.getElementById(x.dataset.badId)?.remove(); });
  };
  let badSeq = 0;
  document.addEventListener('invalid', (e) => {
    const el = e.target;
    e.preventDefault();
    const text = badText(el);
    if (!firstBad) {
      firstBad = el;
      setTimeout(() => {
        const t = firstBad; firstBad = null;
        if (t.checkVisibility && !t.checkVisibility()) { appAlert(T('ยังกรอกข้อมูลไม่ครบ: {text}', { text: badText(t) })); return; }
        t.focus({ preventScroll: true });
        t.scrollIntoView({ block: 'center', behavior: 'smooth' });
      });
    }
    // ปุ่มเลือก (radio) ชุดเดียวกันแสดงข้อความครั้งเดียว
    if (el.type === 'radio' && el.form && el.form.querySelector(`input[name="${CSS.escape(el.name)}"]`) !== el) return;
    clearBad(el);
    const note = document.createElement('div');
    note.className = 'field-bad'; note.id = `bad${++badSeq}`; note.textContent = text;
    el.dataset.badId = note.id;
    el.classList.add('is-invalid'); el.setAttribute('aria-invalid', 'true');
    (el.closest('.input-group, .form-check, .choice-row') || el).after(note);
  }, true);
  ['input', 'change'].forEach((t) => document.addEventListener(t, (e) => { if (e.target.matches?.('input, select, textarea')) clearBad(e.target); }));

  // ตาราง .table-stack บนมือถือแสดงเป็นการ์ด ใช้หัวคอลัมน์เป็นชื่อกำกับแต่ละช่อง
  const labelStacks = () => document.querySelectorAll('.table-stack').forEach((t) => {
    const heads = [...t.querySelectorAll('thead th')].map((h) => h.textContent.trim());
    t.querySelectorAll('tbody tr').forEach((tr) => [...tr.cells].forEach((td, i) => { if (td.colSpan === 1 && i && heads[i]) td.dataset.label = heads[i]; }));
  });
  labelStacks();

  // ---------- ค้นหา/กรองทันที: ฟอร์ม data-live ดึงหน้าเดิมพร้อมตัวกรอง แล้วแทนที่ทุกส่วนรอบฟอร์ม ----------
  const swapAround = (oldEl, newEl, oldForm, newForm) => {
    if (oldEl === oldForm) return;
    const a = [...oldEl.childNodes].find((n) => n.contains(oldForm));
    const b = [...newEl.childNodes].find((n) => n.contains(newForm));
    if (!a || !b) return;
    while (oldEl.firstChild !== a) oldEl.firstChild.remove();
    while (oldEl.lastChild !== a) oldEl.lastChild.remove();
    while (newEl.firstChild !== b) a.before(newEl.firstChild);
    while (b.nextSibling) oldEl.append(b.nextSibling);
    swapAround(a, b, oldForm, newForm);
  };
  // ช่องนอกฟอร์มกรองที่พิมพ์ค้างไว้ (เช่น คะแนน) จะหายเมื่อเปลี่ยนตัวกรอง
  const isDirty = (form) => [...document.querySelectorAll('main form[method="post"] :is(input, textarea, select)')].some((el) => {
    if (form.contains(el) || el.type === 'hidden') return false;
    if (el.type === 'checkbox' || el.type === 'radio') return el.checked !== el.defaultChecked;
    if (el.tagName === 'SELECT') {
      const o = [...el.options]; const d = o.findIndex((x) => x.defaultSelected);
      return el.selectedIndex !== Math.max(0, d);
    }
    return el.type === 'file' ? el.files.length > 0 : el.value !== el.defaultValue;
  });
  const liveForms = [...document.querySelectorAll('form[data-live]')];
  liveForms.forEach((form, idx) => {
    form.classList.add('live-on');
    const main = form.closest('main');
    const say = document.createElement('div');
    say.className = 'visually-hidden'; say.setAttribute('role', 'status'); document.body.append(say);
    let timer = null; let ctl = null; let asking = false; let last = new URLSearchParams(new FormData(form)).toString();
    const run = async () => {
      clearTimeout(timer);
      const params = new URLSearchParams([...new FormData(form)].filter(([, v]) => v !== ''));
      const key = params.toString();
      if (key === last || asking) return;
      if (isDirty(form)) {
        asking = true;
        const go = await appConfirm('มีข้อมูลที่ยังไม่ได้บันทึกในหน้านี้ กรองต่อ? ข้อมูลที่กรอกค้างไว้จะหาย', { tone: 'danger', ok: 'กรองต่อ' });
        asking = false;
        if (!go) return;
      }
      last = key;
      ctl?.abort(); ctl = new AbortController();
      const url = new URL(form.action || location.href, location.href);
      url.search = key; url.hash = '';
      main.setAttribute('aria-busy', 'true');
      try {
        const r = await fetch(url, { credentials: 'same-origin', signal: ctl.signal });
        if (!r.ok || r.redirected) { location.href = url; return; }
        const doc = new DOMParser().parseFromString(await r.text(), 'text/html');
        const other = doc.querySelectorAll('form[data-live]')[idx];
        if (!other) { location.href = url; return; }
        swapAround(main, other.closest('main'), form, other);
        labelStacks();
        history.replaceState(null, '', url);
        main.removeAttribute('aria-busy');
        say.textContent = ''; setTimeout(() => { say.textContent = T('อัปเดตผลการค้นหาแล้ว'); }, 50);
      } catch (err) {
        if (err.name === 'AbortError') return;
        main.removeAttribute('aria-busy');
        last = null;
        toast(T('โหลดผลไม่สำเร็จ ลองใหม่อีกครั้ง'));
      }
    };
    form.addEventListener('input', (e) => {
      clearTimeout(timer);
      timer = setTimeout(run, e.target.matches('input:not([type=checkbox])') ? 400 : 0);
    });
    form.addEventListener('submit', (e) => { e.preventDefault(); run(); });
  });

  // ปุ่มคัดลอกข้อมูล: ดึงข้อมูลชุดเดียวกับไฟล์ส่งออก แล้วใส่คลิปบอร์ด (หัวข้อ 8)
  document.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-copy-url]');
    if (!btn) return;
    e.preventDefault();
    const url = btn.dataset.copyUrl;
    let rows = 0;
    const fetchText = fetch(url, { credentials: 'same-origin' }).then(async (r) => {
      if (!r.ok) throw new Error(r.status);
      rows = parseInt(r.headers.get('X-Row-Count') || '0', 10);
      return r.text();
    });
    try {
      if (window.ClipboardItem && navigator.clipboard?.write) {
        // Safari ต้องสร้าง ClipboardItem ภายใน user gesture
        const item = new ClipboardItem({ 'text/plain': fetchText.then((t) => new Blob([t], { type: 'text/plain' })) });
        await navigator.clipboard.write([item]);
      } else {
        const text = await fetchText;
        await navigator.clipboard.writeText(text);
      }
      await fetchText;
      toast(`คัดลอกแล้ว ${rows} แถว`);
    } catch (err) {
      try {
        const text = await fetchText;
        const ta = document.createElement('textarea');
        ta.value = text; document.body.appendChild(ta); ta.select();
        document.execCommand('copy'); ta.remove();
        toast(`คัดลอกแล้ว ${rows} แถว`);
      } catch (e2) {
        toast('คัดลอกไม่สำเร็จ (ต้องใช้ HTTPS และมีสิทธิ์เข้าถึงข้อมูล)');
      }
    }
  });

  // ยืนยันก่อนส่งฟอร์มที่สำคัญ
  document.addEventListener('submit', (e) => {
    const f = e.target;
    const btn = e.submitter;
    const msg = f.dataset.confirm || btn?.dataset.confirm;
    if (!msg || e.defaultPrevented) return;
    if (f.dataset.confirmed) { delete f.dataset.confirmed; return; }
    e.preventDefault();
    appConfirm(msg).then((ok) => {
      if (!ok) return;
      f.dataset.confirmed = '1';
      f.requestSubmit(btn && btn.form === f ? btn : undefined);
      delete f.dataset.confirmed;
    });
  });

  // ตรวจรหัสนักศึกษาสด (หน้า ลงทะเบียน)
  const code = document.getElementById('student_code');
  if (code) {
    const out = document.getElementById('code_info');
    const check = async () => {
      const v = code.value.trim();
      if (!/^\d{9}$/.test(v)) { out.textContent = T('รหัสนักศึกษา 9 หลัก'); out.className = 'form-text'; return; }
      const r = await fetch(`/api/parse-code?code=${v}`);
      const d = await r.json();
      if (!d.ok) { out.textContent = T('รูปแบบไม่ถูกต้อง'); return; }
      const type = { SCI: T('นักศึกษาคณะวิทยาศาสตร์ฯ'), OTHER_MRU: T('นักศึกษา มรย. ต่างคณะ') }[d.account_type];
      out.className = 'form-text text-success';
      const parts = [type, d.program, d.year_level && T('ชั้นปี {n}', { n: d.year_level }), T('ปีเข้า {n}', { n: d.admit_year })];
      out.textContent = parts.filter(Boolean).join(' · ') + (d.needs_review ? ` ${T('(รอผู้ดูแลตรวจสาขา)')}` : '');
    };
    code.addEventListener('input', check);
    check();
  }

  // ย่อรูปที่เบราว์เซอร์ก่อนอัปโหลด และตรวจขนาด/จำนวนไฟล์
  const maxMB = parseFloat(document.querySelector('meta[name="max-file-mb"]')?.content || '2');
  const MAX_SIDE = 1600;

  function resizeImage(file) {
    return new Promise((resolve) => {
      if (!/^image\/(jpeg|png|webp)$/.test(file.type)) return resolve(file);
      const img = new Image();
      const url = URL.createObjectURL(file);
      img.onload = () => {
        URL.revokeObjectURL(url);
        const scale = Math.min(1, MAX_SIDE / Math.max(img.width, img.height));
        if (scale === 1 && file.size < 400 * 1024) return resolve(file);
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        canvas.toBlob((blob) => {
          if (!blob || blob.size >= file.size) return resolve(file);
          const name = file.name.replace(/\.[^.]+$/, '') + '.jpg';
          resolve(new File([blob], name, { type: 'image/jpeg' }));
        }, 'image/jpeg', 0.82);
      };
      img.onerror = () => { URL.revokeObjectURL(url); resolve(file); };
      img.src = url;
    });
  }

  document.addEventListener('change', async (e) => {
    const input = e.target;
    if (!(input instanceof HTMLInputElement) || input.type !== 'file' || !input.files.length) return;
    const maxFiles = parseInt(input.dataset.maxFiles || '0', 10);
    if (maxFiles && input.files.length > maxFiles) {
      appAlert(`เลือกได้ไม่เกิน ${maxFiles} ไฟล์`);
      input.value = '';
      return;
    }
    const dt = new DataTransfer();
    for (const f of input.files) {
      const out = await resizeImage(f);
      if (out.size > maxMB * 1024 * 1024) {
        appAlert(`ไฟล์ ${f.name} ใหญ่เกิน ${maxMB} MB`);
        input.value = '';
        input.dispatchEvent(new Event('change', { bubbles: true }));
        return;
      }
      dt.items.add(out);
    }
    input.files = dt.files;
  });

  // ---------- รูปโปรไฟล์: ดูตัวอย่าง ลาก/ซูมเลือกส่วน แล้วส่งเป็นรูปจัตุรัส ----------
  const photoForm = document.querySelector('[data-photo-form]');
  if (photoForm) {
    const input = photoForm.querySelector('input[type=file]');
    const editor = photoForm.querySelector('[data-photo-editor]');
    const canvas = editor.querySelector('canvas');
    const zoom = editor.querySelector('input[type=range]');
    const S = canvas.width;
    let img = null; let x = 0; let y = 0; let drag = null;
    const draw = () => {
      const k = Math.max(S / img.width, S / img.height) * zoom.value;
      const w = img.width * k; const h = img.height * k;
      x = Math.min(0, Math.max(S - w, x)); y = Math.min(0, Math.max(S - h, y));
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, S, S);
      ctx.drawImage(img, x, y, w, h);
    };
    input.addEventListener('change', () => {
      const file = input.files[0];
      img = null; editor.hidden = true;
      if (!file) return;
      const url = URL.createObjectURL(file);
      const im = new Image();
      im.onload = () => {
        URL.revokeObjectURL(url);
        img = im; zoom.value = 1; editor.hidden = false;
        const k = Math.max(S / im.width, S / im.height);
        x = (S - im.width * k) / 2; y = (S - im.height * k) / 2;
        draw();
      };
      im.onerror = () => { URL.revokeObjectURL(url); appAlert('เปิดรูปนี้ไม่ได้ กรุณาใช้ไฟล์ JPG, PNG หรือ WebP'); input.value = ''; };
      im.src = url;
    });
    let last = 1;
    zoom.addEventListener('input', () => {
      const r = zoom.value / last; last = zoom.value;
      x = S / 2 - (S / 2 - x) * r; y = S / 2 - (S / 2 - y) * r;
      if (img) draw();
    });
    input.addEventListener('change', () => { last = 1; });
    canvas.addEventListener('pointerdown', (e) => { drag = [e.clientX, e.clientY]; canvas.setPointerCapture(e.pointerId); });
    canvas.addEventListener('pointermove', (e) => {
      if (!drag || !img) return;
      const k = S / canvas.clientWidth;
      x += (e.clientX - drag[0]) * k; y += (e.clientY - drag[1]) * k;
      drag = [e.clientX, e.clientY];
      draw();
    });
    ['pointerup', 'pointercancel'].forEach((t) => canvas.addEventListener(t, () => { drag = null; }));
    photoForm.addEventListener('submit', (e) => {
      if (!img) return;
      e.preventDefault();
      canvas.toBlob((blob) => {
        const dt = new DataTransfer();
        dt.items.add(new File([blob], 'profile.jpg', { type: 'image/jpeg' }));
        input.files = dt.files;
        photoForm.submit();
      }, 'image/jpeg', 0.88);
    });
  }

  // ---------- ปรับขนาดตัวอักษร (จำใน localStorage) + เปลี่ยนภาษา (จำใน cookie ให้เซิร์ฟเวอร์ส่งหน้าตามภาษาที่เลือก) ----------
  const root = document.documentElement;
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* โหมดส่วนตัว */ } },
  };

  function applyFontSize(fs) {
    if (fs === 'm') delete root.dataset.fs; else root.dataset.fs = fs;
    document.querySelectorAll('button[data-fs]').forEach((b) => b.classList.toggle('active', b.dataset.fs === fs));
  }

  const savedLang = () => (/(?:^|;\s*)sta-lang=en(?:;|$)/.test(document.cookie) ? 'en' : 'th');
  async function changeLang(lang) {
    if (lang === root.lang) return;
    if (isDirty(document.createElement('form')) && !await appConfirm(T('เปลี่ยนภาษา? ข้อมูลที่กรอกค้างไว้จะหาย'), { ok: T('เปลี่ยนภาษา') })) return;
    document.cookie = `sta-lang=${lang};path=/;max-age=31536000;SameSite=Lax`;
    location.replace(location.pathname + location.search);
  }
  // กลับมาด้วยปุ่มย้อนกลับหลังเปลี่ยนภาษา: หน้าที่เบราว์เซอร์จำไว้ยังเป็นภาษาเดิม
  window.addEventListener('pageshow', (e) => {
    if (e.persisted && document.querySelector('button[data-lang]') && savedLang() !== root.lang) location.reload();
  });

  applyFontSize(store.get('sta-fs') || 'm');

  document.addEventListener('click', (e) => {
    const fsBtn = e.target.closest('button[data-fs]');
    if (fsBtn) { store.set('sta-fs', fsBtn.dataset.fs); applyFontSize(fsBtn.dataset.fs); return; }
    const langBtn = e.target.closest('button[data-lang]');
    if (langBtn) changeLang(langBtn.dataset.lang);
  });

  // แถบลอยริมซ้าย: บนจอแคบกดเพื่อกาง กดที่อื่นหรือ Esc เพื่อพับ
  const tools = document.getElementById('viewTools');
  if (tools) {
    const toggle = tools.querySelector('.vt-toggle');
    const setOpen = (on) => { tools.classList.toggle('open', on); toggle.setAttribute('aria-expanded', on); };
    toggle.addEventListener('click', () => { setOpen(true); tools.querySelector('.vt-btn.active')?.focus(); });
    document.addEventListener('click', (e) => { if (!tools.contains(e.target)) setOpen(false); });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && tools.classList.contains('open')) { setOpen(false); toggle.focus(); }
    });
  }

  // ---------- แถบความคืบหน้าระหว่างเปลี่ยนหน้า และปุ่มที่กำลังส่งข้อมูล (กันกดซ้ำ) ----------
  const bar = document.createElement('div');
  bar.className = 'nav-progress'; bar.setAttribute('aria-hidden', 'true');
  document.body.append(bar);
  let barTimer = null;
  const sending = new Set();
  const settle = () => {
    clearTimeout(barTimer); bar.classList.remove('on');
    sending.forEach((b) => b.classList.remove('is-sending')); sending.clear();
  };
  const leaving = () => {
    clearTimeout(barTimer);
    barTimer = setTimeout(() => { bar.classList.add('on'); barTimer = setTimeout(settle, 15000); }, 120);
  };
  window.addEventListener('pageshow', settle); // กลับมาด้วยปุ่มย้อนกลับ
  window.addEventListener('click', (e) => {
    const a = e.target.closest?.('a[href]');
    if (!a || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    if (a.target || a.hasAttribute('download') || a.origin !== location.origin || /^\/export\/|\.(docx|xlsx|csv|pdf)$/.test(a.pathname)) return;
    if (a.hash && a.pathname === location.pathname && a.search === location.search) return;
    leaving();
  });
  window.addEventListener('submit', (e) => {
    const f = e.target;
    if (e.defaultPrevented || f.target || f.method === 'dialog') return;
    if (sending.size && [...sending].some((b) => b.form === f)) { e.preventDefault(); return; }
    if (e.submitter?.classList.contains('btn')) { e.submitter.classList.add('is-sending'); sending.add(e.submitter); }
    leaving();
  });

  // ตัวเลขสรุปนับขึ้นเมื่อเปิดหน้า
  if (matchMedia('(prefers-reduced-motion: no-preference)').matches) {
    document.querySelectorAll('.stat .num').forEach((el) => {
      const end = Number(el.textContent.trim());
      if (!Number.isInteger(end) || end < 2 || el.children.length) return;
      const t0 = performance.now();
      const step = (t) => {
        const k = Math.min(1, Math.max(0, (t - t0) / 600));
        el.textContent = Math.round(end * (1 - (1 - k) ** 3));
        if (k < 1 && el.isConnected) requestAnimationFrame(step); else el.textContent = end;
      };
      requestAnimationFrame(step);
    });
  }

  // เมนูด้านข้าง: จำตำแหน่งที่เลื่อนไว้ข้ามหน้า
  const sideNav = document.getElementById('sideMenu');
  if (sideNav) {
    try { sideNav.scrollTop = Number(sessionStorage.getItem('sta-side') || 0); } catch (e) { /* โหมดส่วนตัว */ }
    const here = sideNav.querySelector('.side-link.active');
    if (here && sideNav.clientHeight) { // เมนูของหน้านี้อยู่นอกกรอบ (หรือใต้แถบล่าง) ให้เลื่อนมาให้เห็น
      const foot = sideNav.querySelector('.side-foot')?.offsetHeight || 0;
      const box = sideNav.getBoundingClientRect(); const r = here.getBoundingClientRect();
      if (r.top < box.top || r.bottom > box.bottom - foot) sideNav.scrollTop += r.top - box.top - (box.height - foot) / 2;
    }
    window.addEventListener('pagehide', () => { try { sessionStorage.setItem('sta-side', sideNav.scrollTop); } catch (e) { /* โหมดส่วนตัว */ } });
  }

  // ---------- กล่องแจ้งเตือนที่ไอคอนกระดิ่ง: ดึงรายการใหม่ทุกครั้งที่เปิด ----------
  const showUnread = (n) => document.querySelectorAll('[data-unread]').forEach((b) => { b.textContent = n; b.hidden = !n; });
  const notePanel = document.getElementById('notePanel');
  if (notePanel && !('popover' in HTMLElement.prototype)) {
    document.querySelectorAll('.bell-btn').forEach((b) => b.addEventListener('click', () => { location.href = notePanel.dataset.all; }));
  } else if (notePanel) {
    const box = notePanel.querySelector('[data-note-body]'); const readBtn = notePanel.querySelector('[data-note-read]');
    const load = async () => {
      box.setAttribute('aria-busy', 'true');
      try {
        const r = await fetch(notePanel.dataset.src, { credentials: 'same-origin' });
        if (r.redirected) { location.reload(); return; } // หมดเวลาเข้าสู่ระบบ
        if (!r.ok) throw new Error(r.status);
        box.innerHTML = await r.text();
        const n = Number(box.querySelector('[data-unread-now]').dataset.unreadNow);
        showUnread(n); readBtn.hidden = !n;
      } catch (e) { box.innerHTML = '<p class="dash-none mb-0"></p>'; box.firstChild.textContent = T('โหลดแจ้งเตือนไม่สำเร็จ ลองใหม่อีกครั้ง'); }
      box.removeAttribute('aria-busy');
    };
    notePanel.addEventListener('beforetoggle', (e) => { if (e.newState === 'open') load(); });
    readBtn.addEventListener('click', async () => {
      readBtn.disabled = true;
      try { await fetch(notePanel.dataset.all, { method: 'POST', credentials: 'same-origin', redirect: 'manual', headers: { 'X-CSRFToken': csrf } }); } catch (e) { /* โหลดใหม่ด้านล่างจะแจ้งเอง */ }
      await load(); readBtn.disabled = false;
    });
  }

  // ไม่มีการขยับเมาส์ พิมพ์ หรือเลื่อนหน้าเกิน IDLE_MS = เปิดทิ้งไว้ หยุดเรียกเซิร์ฟเวอร์เองเพื่อประหยัดโควตาฐานข้อมูล
  const IDLE_MS = 300000;
  let lastUse = Date.now();
  const isIdle = () => Date.now() - lastUse > IDLE_MS;
  ['pointerdown', 'pointermove', 'keydown', 'scroll', 'touchstart'].forEach((t) => addEventListener(t, () => {
    const back = isIdle();
    lastUse = Date.now();
    if (back) document.dispatchEvent(new Event('sta:back'));
  }, { passive: true, capture: true }));

  // ---------- ยอดเข้าชมเว็บไซต์: แจ้ง 1 ครั้งต่อเบราว์เซอร์ต่อวัน (วันตามเวลาไทย) ----------
  const countVisit = () => {
    if (document.hidden) return;
    document.removeEventListener('visibilitychange', countVisit);
    try {
      const day = new Date(Date.now() + 7 * 3600000).toISOString().slice(0, 10);
      if (localStorage.getItem('sta_visit') === day) return;
      localStorage.setItem('sta_visit', day);
    } catch (e) { return; }
    fetch('/api/visit', { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRFToken': csrf } }).catch(() => {});
  };
  document.addEventListener('visibilitychange', countVisit);
  countVisit();

  // ---------- บอกระบบว่ายังใช้งานอยู่ (เฉพาะตอนที่แท็บเปิดให้เห็นและมีคนใช้) และอัปเดตตัวเลขแจ้งเตือนที่กระดิ่ง ----------
  if (document.body.hasAttribute('data-online')) {
    const PING_MS = 300000; // ทุก 5 นาที (ONLINE_MINUTES ใน presence.py ต้องมากกว่านี้)
    let lastPing = Date.now(); let unread = Number(document.querySelector('[data-unread]')?.textContent || 0);
    const ping = async () => {
      if (document.hidden || isIdle() || Date.now() - lastPing < PING_MS - 1000) return;
      lastPing = Date.now();
      try {
        const r = await fetch('/api/ping', { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRFToken': csrf } });
        if (r.status === 401) { clearInterval(timer); return; }
        const d = await r.json();
        showUnread(d.unread);
        if (d.unread > unread) { toast(T('มีการแจ้งเตือนใหม่')); document.querySelectorAll('.bell-btn .bi-bell').forEach((b) => b.classList.add('is-ringing')); }
        unread = d.unread;
      } catch (e) { /* เครือข่ายหลุดชั่วคราว รอบหน้าลองใหม่ */ }
    };
    const timer = setInterval(ping, 30000); // แค่เช็กในเครื่องว่าครบเวลาหรือยัง ไม่ได้เรียกเซิร์ฟเวอร์ทุกครั้ง
    document.addEventListener('visibilitychange', ping);
    document.addEventListener('sta:back', ping);
  }

  // เวลาที่อยู่ในระบบ นับต่อทุกวินาทีจากค่าที่เซิร์ฟเวอร์ส่งมา: <span data-elapsed="วินาที"> (รูปแบบเดียวกับ presence.duration)
  if (document.querySelector('[data-elapsed], #onlineList')) {
    const from = new WeakMap();
    setInterval(() => document.querySelectorAll('[data-elapsed]').forEach((el) => {
      if (el.closest('.is-paused')) return;
      if (!from.has(el)) from.set(el, Date.now() - Number(el.dataset.elapsed) * 1000 - 1000);
      const n = Math.floor((Date.now() - from.get(el)) / 1000);
      const h = Math.floor(n / 3600); const m = Math.floor(n / 60) % 60; const s = n % 60;
      el.textContent = `${h ? `${h} ชม. ` : ''}${h || m ? `${m} นาที ${String(s).padStart(2, '0')}` : s} วินาที`;
    }), 1000);
  }

  // ส่วนของหน้าที่ดึงข้อมูลใหม่เอง: <div id="..." data-refresh="วินาที">
  const auto = document.querySelector('[data-refresh][id]');
  if (auto) {
    const id = auto.id;
    const every = Number(auto.dataset.refresh) * 1000;
    let lastLoad = Date.now();
    const reload = async () => {
      if (document.hidden || Date.now() - lastLoad < every - 1000) return;
      if (isIdle()) { document.getElementById(id)?.classList.add('is-paused'); return; }
      lastLoad = Date.now();
      try {
        const r = await fetch(location.href, { credentials: 'same-origin', headers: { 'X-Refresh': '1' } });
        if (!r.ok || r.redirected) return;
        const fresh = new DOMParser().parseFromString(await r.text(), 'text/html').getElementById(id);
        if (fresh) document.getElementById(id)?.replaceWith(fresh);
      } catch (e) { /* รอบหน้าลองใหม่ */ }
    };
    setInterval(reload, every);
    document.addEventListener('visibilitychange', reload);
    document.addEventListener('sta:back', reload);
  }

  window.postJSON =(url, data) => fetch(url, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf }, body: JSON.stringify(data),
  });
})();

// ถามก่อนออกจากหน้าเว็บไซต์ไปยังระบบบริหารสโมสร (เข้าสู่ระบบ/สมัครสมาชิก)
(function () {
  var box = document.getElementById('sysGate');
  if (!box || !window.bootstrap) return;
  var modal = bootstrap.Modal.getOrCreateInstance(box);
  var go = box.querySelector('[data-gate-go]'), verb = box.querySelector('[data-gate-verb]');
  document.addEventListener('click', function (e) {
    var a = e.target.closest('a[data-gate]');
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    var reg = a.dataset.gate === 'register';
    go.href = a.getAttribute('href');
    go.textContent = window.staText(reg ? 'ใช่ ไปหน้าสมัครสมาชิก' : 'ใช่ ไปหน้าเข้าสู่ระบบ');
    verb.textContent = reg ? verb.dataset.register : verb.dataset.login;
    modal.show();
  });
})();

// ปุ่มคัดลอกข้อความในหน้า (data-copy="#id") เช่น รหัสผ่านชั่วคราว
document.addEventListener('click', function (e) {
  var btn = e.target.closest('[data-copy]');
  if (!btn) return;
  var el = document.querySelector(btn.dataset.copy);
  if (!el || !navigator.clipboard) return;
  navigator.clipboard.writeText(el.textContent.trim()).then(function () {
    if (window.appToast) window.appToast(window.staText('คัดลอกแล้ว'));
  });
});

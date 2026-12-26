// Camera / image QR scanning. The browser decodes the QR; the server decrypts and looks up the record.
(() => {
  const scanner = document.getElementById("scanner");
  const statusEl = document.getElementById("status");
  const startBtn = document.getElementById("startBtn");
  const stopBtn = document.getElementById("stopBtn");
  const fileInput = document.getElementById("fileInput");
  const plainCard = document.getElementById("plainCard");
  const plainText = document.getElementById("plainText");

  if (typeof Html5Qrcode === "undefined") {
    setStatus("Scanner library failed to load. Check your internet connection.", "err");
    return;
  }
  const qr = new Html5Qrcode("reader", { verbose: false });
  let busy = false;

  function setStatus(msg, kind = "") { statusEl.textContent = msg; statusEl.className = "status " + kind; }

  async function stopCamera() {
    if (qr.isScanning) await qr.stop().catch(() => {});
    scanner.classList.remove("live");
    startBtn.hidden = false; stopBtn.hidden = true;
  }

  async function handle(text) {
    if (busy) return;
    busy = true;
    scanner.classList.add("found");
    await stopCamera();
    setStatus("QR found. Checking…");
    // Slow or patchy networks: retry the request up to 3 times before giving up.
    const post = async (attempt = 1) => {
      try {
        return await fetch("/api/scan", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ qr: text }),
        });
      } catch (err) {
        if (attempt >= 3) throw new Error("Network problem: couldn't reach Vela Care. Check your connection and try again.");
        setStatus(`Connection is slow. Retrying (${attempt + 1}/3)…`);
        await new Promise((r) => setTimeout(r, 1500 * attempt));
        return post(attempt + 1);
      }
    };
    try {
      const res = await post();
      if (res.status === 401) { location.href = "/login"; return; }
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Scan failed");
      if (data.kind === "referral") {
        setStatus(data.new ? "Referral received. Opening record…" : "Known referral. Opening record…", "ok");
        location.href = data.url;
        return;
      }
      plainText.textContent = data.text;      // ordinary QR: behave like a normal QR viewer
      plainCard.hidden = false;
      setStatus("Scanned a non-Vela Care QR.", "");
    } catch (e) {
      setStatus(e.message, "err");
    } finally {
      busy = false;
      setTimeout(() => scanner.classList.remove("found"), 800);
    }
  }

  startBtn.onclick = async () => {
    plainCard.hidden = true;
    setStatus("Starting camera…");
    try {
      await qr.start({ facingMode: "environment" }, { fps: 10, qrbox: (w, h) => {
        const s = Math.floor(Math.min(w, h) * 0.72); return { width: s, height: s };
      } }, handle, () => {});
      scanner.classList.add("live");
      startBtn.hidden = true; stopBtn.hidden = false;
      setStatus("Scanning… hold the slip steady inside the frame.");
    } catch (e) {
      setStatus("Could not open the camera (" + e + "). Camera needs HTTPS or localhost. You can upload an image instead.", "err");
    }
  };
  stopBtn.onclick = () => { stopCamera(); setStatus(""); };

  fileInput.onchange = async () => {
    const file = fileInput.files[0];
    if (!file) return;
    plainCard.hidden = true;
    await stopCamera();
    scanner.classList.add("live");
    setStatus("Reading image…");
    try {
      const text = await qr.scanFile(file, false);
      await handle(text);
    } catch {
      setStatus("Could not read the QR code. Please retake the photo (avoid blur and glare).", "err");
    } finally {
      scanner.classList.remove("live");
      fileInput.value = "";
    }
  };
})();

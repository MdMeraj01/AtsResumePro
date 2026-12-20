/* Fast client-side WebP converter + KB compressor (ported from EduManage). */
(function () {
  var webpSupportPromise = null;

  function checkWebpSupport() {
    if (webpSupportPromise) return webpSupportPromise;
    webpSupportPromise = new Promise(function (resolve) {
      try {
        var c = document.createElement("canvas");
        c.width = 2;
        c.height = 2;
        if (c.toDataURL("image/webp").indexOf("data:image/webp") === 0 && c.toBlob) {
          c.toBlob(function (b) { resolve(!!(b && b.type === "image/webp")); }, "image/webp", 0.8);
          return;
        }
      } catch (e) {}
      resolve(false);
    });
    return webpSupportPromise;
  }

  function formatSize(bytes) {
    if (bytes >= 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + " MB";
    return Math.max(1, Math.round((bytes || 0) / 1024)) + " KB";
  }

  function canvasToBlob(canvas, mime, quality) {
    return new Promise(function (resolve) {
      if (canvas.toBlob) {
        canvas.toBlob(function (b) { resolve(b); }, mime, quality);
      } else {
        resolve(null);
      }
    });
  }

  async function decodeImage(file) {
    if (typeof createImageBitmap === "function") {
      try {
        return await createImageBitmap(file, { imageOrientation: "from-image" });
      } catch (e) {
        try { return await createImageBitmap(file); } catch (e2) {}
      }
    }
    return new Promise(function (resolve, reject) {
      var url = URL.createObjectURL(file);
      var img = new Image();
      img.onload = function () { URL.revokeObjectURL(url); resolve(img); };
      img.onerror = function (err) { URL.revokeObjectURL(url); reject(err); };
      img.src = url;
    });
  }

  async function compressToWebp(file, opts) {
    opts = opts || {};
    var maxPx = parseInt(opts.maxPx || 1200, 10);
    var targetKb = parseInt(opts.targetKb || 160, 10);
    var targetBytes = targetKb * 1024;
    if (!file) return file;

    var alreadyWebp = (file.type === "image/webp") || /\.webp$/i.test(file.name || "");
    if (alreadyWebp && file.size <= targetBytes) return file;

    var useWebp = await checkWebpSupport();
    if (!useWebp) return file; // Backend Pillow converts any format to WebP cleanly

    var bmp = null;
    var canvas = null;
    try {
      bmp = await decodeImage(file);
      var sw = bmp.width || bmp.naturalWidth;
      var sh = bmp.height || bmp.naturalHeight;
      if (!sw || !sh) return file;

      var scale = Math.min(1, maxPx / Math.max(sw, sh));
      var tw = Math.max(1, Math.round(sw * scale));
      var th = Math.max(1, Math.round(sh * scale));

      canvas = document.createElement("canvas");
      canvas.width = tw;
      canvas.height = th;
      var ctx = canvas.getContext("2d");
      if (!ctx) return file;
      ctx.drawImage(bmp, 0, 0, tw, th);

      var bestBlob = null;
      var quals = [0.80, 0.65, 0.50];
      for (var i = 0; i < quals.length; i++) {
        var wb = await canvasToBlob(canvas, "image/webp", quals[i]);
        if (!wb) continue;
        bestBlob = wb;
        if (wb.size <= targetBytes) break;
      }
      if (!bestBlob) return file;
      if (alreadyWebp && bestBlob.size >= file.size) return file;

      var baseName = (file.name || "photo").replace(/\.[^.]+$/, "") || "photo";
      return new File([bestBlob], baseName + ".webp", { type: "image/webp", lastModified: Date.now() });
    } catch (e) {
      return file;
    } finally {
      if (bmp && typeof bmp.close === "function") {
        try { bmp.close(); } catch (e) {}
      }
      if (canvas) {
        canvas.width = 0;
        canvas.height = 0;
      }
    }
  }

  window.ATSImageCompress = {
    compressToWebp: compressToWebp,
    formatSize: formatSize
  };
})();

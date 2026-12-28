(() => {
  "use strict";
  const GB = window.Greenbook;
  const $ = (id) => document.getElementById(id);

  function paragraph(text, className = "") {
    const p = document.createElement("p");
    if (className) p.className = className;
    p.textContent = text;
    return p;
  }

  async function refresh() {
    const box = $("wa-status");
    try {
      const data = await GB.api("/api/whatsapp/link");
      box.innerHTML = "";
      if (!data.available) {
        box.append(paragraph("WhatsApp practice isn't switched on for GoldBook yet. Check back soon."));
        $("wa-link-btn").hidden = true;
        return;
      }
      if (data.startLink) {
        $("wa-open").href = data.startLink;
        $("wa-open").hidden = false;
      }
      if (data.linked) {
        box.append(paragraph(`Linked to the WhatsApp number ending ${data.phone.slice(-4)}. ${data.answered} questions answered there, ${data.correct} correct.`));
        $("wa-unlink").hidden = false;
        $("wa-link-btn").textContent = "Link a different number";
      } else {
        box.append(paragraph(`Not linked yet. GoldBook's WhatsApp number is ${data.number}. Save it, then get a code below and send it from your phone.`));
        $("wa-unlink").hidden = true;
        $("wa-link-btn").textContent = "Get a link code";
      }
    } catch (error) {
      box.innerHTML = "";
      box.append(paragraph(error.message, "fine-print"));
    }
  }

  async function makeCode() {
    const button = $("wa-link-btn");
    button.disabled = true;
    try {
      const data = await GB.api("/api/whatsapp/link", { method: "POST" });
      const box = $("wa-code");
      box.innerHTML = "";
      box.append(paragraph("Send this message to GoldBook on WhatsApp within 15 minutes:"));
      const code = document.createElement("strong");
      code.className = "wa-code-text";
      code.textContent = data.message;
      box.append(code);
      if (data.whatsappLink) {
        const a = document.createElement("a");
        a.className = "btn";
        a.href = data.whatsappLink;
        a.target = "_blank";
        a.rel = "noopener";
        a.textContent = "Send it on WhatsApp";
        box.append(a);
      }
      box.hidden = false;
    } catch (error) {
      GB.showToast(error.message, "error");
    } finally {
      button.disabled = false;
    }
  }

  async function unlink() {
    if (!window.confirm("Unlink your WhatsApp number? Practice on WhatsApp will stop saving to this account.")) return;
    try {
      await GB.api("/api/whatsapp/link", { method: "DELETE" });
      GB.showToast("WhatsApp number unlinked.");
      $("wa-code").hidden = true;
      refresh();
    } catch (error) {
      GB.showToast(error.message, "error");
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await window.GreenbookAuth.ready.catch(() => null);
    $("wa-link-btn").addEventListener("click", makeCode);
    $("wa-unlink").addEventListener("click", unlink);
    refresh();
  });
})();

    document.addEventListener("DOMContentLoaded", () => {
        const alertBox = document.getElementById("alert-box");
        const mascot = document.getElementById("mascot");
        const pupils = document.getElementById("pupils");

        function mood(m) {
            if (mascot) {
                mascot.setAttribute("class", "mascot " + m);
            }
        }

        function look(x, y) {
            if (pupils) {
                pupils.style.transform = `translate(${x}px, ${y}px)`;
            }
        }

        let lastTyped = 0;
        let mascotCenter = null;
        let pointerRafId = null;
        let lastMouseX = 0;
        let lastMouseY = 0;

        function updateMascotCenter() {
            if (!mascot) return;
            const r = mascot.getBoundingClientRect();
            mascotCenter = {
                x: r.left + r.width * 0.5,
                y: r.top + r.height * (65 / 230),
            };
        }

        if (mascot) {
            updateMascotCenter();
            window.addEventListener("resize", updateMascotCenter, {
                passive: true,
            });
            window.addEventListener("scroll", updateMascotCenter, {
                passive: true,
            });
        }

        function renderEyeTracking() {
            pointerRafId = null;
            if (Date.now() - lastTyped < 1000 || !mascot || !mascotCenter) return;
            const dx = lastMouseX - mascotCenter.x;
            const dy = lastMouseY - mascotCenter.y;
            const dist = Math.hypot(dx, dy) || 1;
            const f = Math.min(1, dist / 160);
            look((dx / dist) * 2.6 * f, (dy / dist) * 3.2 * f);
        }

        document.addEventListener(
            "pointermove",
            (e) => {
                lastMouseX = e.clientX;
                lastMouseY = e.clientY;
                if (pointerRafId === null) {
                    pointerRafId = requestAnimationFrame(renderEyeTracking);
                }
            },
            {passive: true},
        );

        document.addEventListener("mouseleave", () => {
            if (pointerRafId !== null) {
                cancelAnimationFrame(pointerRafId);
                pointerRafId = null;
            }
            look(0, 0);
        });

        function showAlert(msg, type = "error") {
            if (!alertBox) return;
            alertBox.textContent = msg;
            alertBox.className = `alert alert-${type}`;
            alertBox.classList.remove("hidden");
        }

        function hideAlert() {
            if (!alertBox) return;
            alertBox.classList.add("hidden");
        }

        function setButtonLoading(btn, isLoading) {
            if (!btn) return;
            const textSpan = btn.querySelector(".btn-text");
            const spinner = btn.querySelector(".btn-spinner");
            btn.disabled = isLoading;
            if (isLoading) {
                if (spinner) spinner.classList.remove("hidden");
                if (textSpan) textSpan.style.opacity = "0.7";
            } else {
                if (spinner) spinner.classList.add("hidden");
                if (textSpan) textSpan.style.opacity = "1";
            }
        }

        // =========================================================================
        // مدیریت تب‌ها (با استایل کپسولی و ناوبری کامل)
        // =========================================================================
        const tabBtns = document.querySelectorAll("#tabs .tab, .auth-tab-btn");
        const authPanels = document.querySelectorAll(".auth-panel");

        tabBtns.forEach((btn) => {
            btn.addEventListener("click", () => {
                const targetId = btn.getAttribute("data-target");
                tabBtns.forEach((b) => {
                    b.classList.remove("active");
                    b.setAttribute("aria-selected", "false");
                    b.setAttribute("tabindex", "-1");
                });
                authPanels.forEach((p) => p.classList.add("hidden"));

                btn.classList.add("active");
                btn.setAttribute("aria-selected", "true");
                btn.setAttribute("tabindex", "0");

                const targetPanel = document.getElementById(targetId);
                if (targetPanel) {
                    targetPanel.classList.remove("hidden");
                    const firstInput = targetPanel.querySelector(
                        "input:not([type='hidden']):not([disabled])",
                    );
                    if (firstInput) firstInput.focus();
                }
                mood("idle");
                hideAlert();
            });
        });

        const tabsContainer = document.getElementById("tabs");
        if (tabsContainer) {
            tabsContainer.addEventListener("keydown", (e) => {
                if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
                    e.preventDefault();
                    const passBtn = document.getElementById("tab-password-btn");
                    const otpBtn = document.getElementById("tab-otp-btn");
                    if (passBtn && otpBtn) {
                        const isPass = passBtn.getAttribute("aria-selected") === "true";
                        const nextBtn = isPass ? otpBtn : passBtn;
                        nextBtn.click();
                        nextBtn.focus();
                    }
                }
            });
        }

        // =========================================================================
        // تعاملات رمز عبور و انیمیشن ماسکوت
        // =========================================================================
        const usernameInput = document.getElementById("username");
        const passwordInput = document.getElementById("password");
        const eyeBtn = document.getElementById("eye");
        const capsHint = document.getElementById("capsHint");
        const rememberCheckbox = document.getElementById("remember");

        try {
            const savedUser = localStorage.getItem("sso_remember_user");
            if (savedUser && usernameInput) {
                usernameInput.value = savedUser;
                if (rememberCheckbox) rememberCheckbox.checked = true;
            }
        } catch (e) {
        }

        if (usernameInput) {
            usernameInput.addEventListener("focus", () => mood("typing"));
            usernameInput.addEventListener("input", (e) => {
                mood("typing");
                lastTyped = Date.now();
                const r = Math.min(e.target.value.length, 24) / 24;
                look(r * 5 - 2.5, 2.5);
            });
            usernameInput.addEventListener("blur", () => {
                if (!passwordInput || !passwordInput.matches(":focus"))
                    mood("idle");
            });
        }

        if (passwordInput) {
            passwordInput.addEventListener("focus", () => {
                mood(passwordInput.type === "password" ? "hiding" : "typing");
            });
            passwordInput.addEventListener("blur", () => {
                mood("idle");
                if (capsHint) capsHint.hidden = true;
            });
            const checkCaps = (e) => {
                if (capsHint && e && typeof e.getModifierState === "function") {
                    capsHint.hidden = !e.getModifierState("CapsLock");
                }
            };
            passwordInput.addEventListener("keydown", checkCaps);
            passwordInput.addEventListener("keyup", checkCaps);
        }

        if (eyeBtn && passwordInput) {
            eyeBtn.addEventListener("click", () => {
                const isPassword = passwordInput.type === "password";
                passwordInput.type = isPassword ? "text" : "password";
                eyeBtn.textContent = isPassword ? "پنهان" : "نمایش";
                eyeBtn.setAttribute("aria-pressed", String(isPassword));
                if (document.activeElement === passwordInput) {
                    mood(isPassword ? "typing" : "hiding");
                }
                passwordInput.focus();
            });
        }

        // =========================================================================
        // تعاملات جذاب و سخنگوی ماسکوت (Fun Interactive & Speaking Mascot)
        // =========================================================================
        const mascotBubble = document.getElementById("mascot-bubble");
        const mascotSpeechText = document.getElementById("mascot-speech-text");
        const mascotBox = document.querySelector(".mascot-box");

        const mascotPhrases = [
            { text: "سلام دخترم! 👋🌸", speech: "سلام دخترم" },
            { text: "سلام دخترم! خوش اومدی، روزت پر از موفقیت 💕", speech: "سلام دخترم! خوش اومدی، روزت بخیر و شادی" },
            { text: "سلام دخترم! همیشه بدرخشی و شاد باشی ✨", speech: "سلام دخترم! همیشه بدرخشی و موفق باشی" },
            { text: "سلام دخترم! با انرژی برو برای یادگیری 🌺", speech: "سلام دخترم! با انرژی برو برای یادگیری" },
            { text: "سلام دخترم! هر سوالی داشتی من اینجام 😊", speech: "سلام دخترم! هر سوالی داشتی من پیشتم" },
            { text: "سلام دخترم! خسته نباشی قهرمان، پرامید باش! 🌟", speech: "سلام دخترم! خسته نباشی قهرمان" },
        ];

        let phraseIndex = 0;
        let bubbleTimeout = null;

        function playCheerfulChime() {
            try {
                const AudioCtx = window.AudioContext || window.webkitAudioContext;
                if (!AudioCtx) return;
                const ctx = new AudioCtx();
                if (ctx.state === "suspended") {
                    ctx.resume();
                }
                const now = ctx.currentTime;
                // C5, E5, G5, C6 notes (زنگوله آرام و شاد)
                const notes = [523.25, 659.25, 783.99, 1046.50];
                notes.forEach((freq, i) => {
                    const osc = ctx.createOscillator();
                    const gain = ctx.createGain();
                    osc.type = "sine";
                    osc.frequency.setValueAtTime(freq, now + i * 0.07);

                    gain.gain.setValueAtTime(0, now + i * 0.07);
                    gain.gain.linearRampToValueAtTime(0.12, now + i * 0.07 + 0.02);
                    gain.gain.exponentialRampToValueAtTime(0.001, now + i * 0.07 + 0.32);

                    osc.connect(gain);
                    gain.connect(ctx.destination);

                    osc.start(now + i * 0.07);
                    osc.stop(now + i * 0.07 + 0.33);
                });
            } catch (e) {
                // AudioContext not supported or restricted
            }
        }

        function speakText(text) {
            if ("speechSynthesis" in window) {
                try {
                    window.speechSynthesis.cancel();
                    const utter = new SpeechSynthesisUtterance(text);
                    utter.lang = "fa-IR";
                    utter.rate = 0.95;
                    utter.pitch = 1.25;

                    const voices = window.speechSynthesis.getVoices();
                    const faVoice = voices.find(
                        (v) =>
                            v.lang.toLowerCase().includes("fa") ||
                            v.lang.toLowerCase().includes("per")
                    );
                    if (faVoice) utter.voice = faVoice;
                    window.speechSynthesis.speak(utter);
                } catch (e) {
                    // Ignore speech errors
                }
            }
        }

        function spawnHeartParticles() {
            if (!mascotBox) return;
            const symbols = ["💖", "🌸", "✨", "💕", "🌺"];
            for (let i = 0; i < 5; i++) {
                const particle = document.createElement("span");
                particle.className = "mascot-burst-particle";
                particle.textContent = symbols[i % symbols.length];
                const offsetX = (Math.random() - 0.5) * 120;
                const offsetY = -40 - Math.random() * 50;
                particle.style.setProperty("--tx", `${offsetX}px`);
                particle.style.setProperty("--ty", `${offsetY}px`);
                particle.style.left = `calc(50% + ${(Math.random() - 0.5) * 40}px)`;
                particle.style.top = "60px";
                mascotBox.appendChild(particle);
                setTimeout(() => particle.remove(), 1200);
            }
        }

        function triggerMascotSpeak() {
            const current = mascotPhrases[phraseIndex % mascotPhrases.length];
            phraseIndex++;

            if (mascotBubble && mascotSpeechText) {
                mascotSpeechText.textContent = current.text;
                mascotBubble.classList.remove("show");
                // Trigger reflow for replay animation
                void mascotBubble.offsetWidth;
                mascotBubble.classList.add("show");

                if (bubbleTimeout) clearTimeout(bubbleTimeout);
                bubbleTimeout = setTimeout(() => {
                    mascotBubble.classList.remove("show");
                }, 4800);
            }

            mood("speaking");
            playCheerfulChime();
            speakText(current.speech);
            spawnHeartParticles();

            setTimeout(() => {
                if (
                    !passwordInput?.matches(":focus") &&
                    !usernameInput?.matches(":focus") &&
                    !otpUsernameInput?.matches(":focus")
                ) {
                    mood("idle");
                }
            }, 1800);
        }

        if (mascot) {
            mascot.addEventListener("click", triggerMascotSpeak);
            mascot.addEventListener("keydown", (e) => {
                if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    triggerMascotSpeak();
                }
            });
        }

        if (mascotBubble) {
            mascotBubble.addEventListener("click", triggerMascotSpeak);
        }

        // =========================================================================
        // فرم ورود مستقیم با پسورد (AJAX)
        // =========================================================================
        const loginForm = document.getElementById("login-form");
        const loginBtn = document.getElementById("login-btn");
        const userTypeSelect = document.getElementById("user_type");

        // مدیریت تاگل و دکمه‌های انتخابگر نوع کاربری (دانشجو / استاد / کارمند)
        const userTypeBtns = document.querySelectorAll(".user-type-btn");
        const userTypeHint = document.getElementById("user-type-hint-text") || document.getElementById("oauth-user-type-hint-text");

        function setUserType(val) {
            const currentInputs = document.querySelectorAll('input[name="user_type"]');
            currentInputs.forEach(input => {
                input.value = val;
                input.dispatchEvent(new Event("change"));
            });
            userTypeBtns.forEach(btn => {
                const isActive = btn.dataset.value === val;
                btn.classList.toggle("active", isActive);
                btn.setAttribute("aria-checked", isActive ? "true" : "false");
                if (isActive && userTypeHint && btn.dataset.hint) {
                    userTypeHint.textContent = btn.dataset.hint;
                }
            });
        }

        userTypeBtns.forEach(btn => {
            btn.addEventListener("click", (e) => {
                e.preventDefault();
                const val = btn.dataset.value;
                setUserType(val);
            });
        });

        if (userTypeSelect && usernameInput) {
            const updatePlaceholder = () => {
                const val = userTypeSelect.value;
                if (val === "teacher") {
                    usernameInput.placeholder = "مثال: کد استادی یا کد ملی";
                } else if (val === "local") {
                    usernameInput.placeholder = "مثال: admin یا نام کاربری کارمند";
                } else {
                    usernameInput.placeholder = "مثال: شماره دانشجویی یا کد ملی";
                }
            };
            userTypeSelect.addEventListener("change", updatePlaceholder);
            updatePlaceholder();
        }

        if (loginForm) {
            loginForm.addEventListener("submit", async (e) => {
                e.preventDefault();
                hideAlert();

                const username = usernameInput ? usernameInput.value.trim() : "";
                const password = passwordInput ? passwordInput.value : "";
                const user_type = userTypeSelect ? userTypeSelect.value : "student";
                const wantsurl = document.getElementById("wantsurl")
                    ? document.getElementById("wantsurl").value
                    : null;

                if (!username || !password) {
                    showAlert("لطفاً نام کاربری و رمز عبور را وارد نمایید.", "error");
                    mood("wrong");
                    return;
                }

                if (rememberCheckbox && rememberCheckbox.checked) {
                    try {
                        localStorage.setItem("sso_remember_user", username);
                    } catch (err) {
                    }
                } else {
                    try {
                        localStorage.removeItem("sso_remember_user");
                    } catch (err) {
                    }
                }

                setButtonLoading(loginBtn, true);
                mood("loading");

                try {
                    const res = await fetch("/api/login", {
                        method: "POST",
                        headers: {"Content-Type": "application/json"},
                        body: JSON.stringify({
                            username,
                            password,
                            user_type,
                            wantsurl,
                        }),
                    });

                    const data = await res.json().catch(() => ({}));

                    if (res.ok && data.success) {
                        mood("success");
                        showAlert(
                            "ورود با موفقیت انجام شد. در حال انتقال...",
                            "success",
                        );
                        setTimeout(() => {
                            window.location.href = data.redirect_url || "/";
                        }, 600);
                    } else {
                        mood("wrong");
                        showAlert(
                            data.detail ||
                            data.message ||
                            "نام کاربری یا رمز عبور اشتباه است.",
                            "error",
                        );
                        setButtonLoading(loginBtn, false);
                        if (passwordInput) {
                            passwordInput.select();
                            passwordInput.focus();
                        }
                    }
                } catch (err) {
                    mood("wrong");
                    showAlert(
                        "خطا در برقراری ارتباط با سرور. لطفاً مجدداً تلاش کنید.",
                        "error",
                    );
                    setButtonLoading(loginBtn, false);
                }
            });
        }

        // =========================================================================
        // فرم OAuth2 مودل (POST مستقیم)
        // =========================================================================
        const oauthForm = document.getElementById("oauth-login-form");
        const oauthBtn = document.getElementById("oauth-login-btn");

        if (oauthForm) {
            oauthForm.addEventListener("submit", () => {
                const username = usernameInput ? usernameInput.value.trim() : "";
                if (rememberCheckbox && rememberCheckbox.checked) {
                    try {
                        localStorage.setItem("sso_remember_user", username);
                    } catch (err) {
                    }
                } else {
                    try {
                        localStorage.removeItem("sso_remember_user");
                    } catch (err) {
                    }
                }
                setButtonLoading(oauthBtn, true);
                mood("loading");
            });
        }

        // =========================================================================
        // بخش ورود پیامکی (OTP)
        // =========================================================================
        const otpLoginForm = document.getElementById("otp-login-form");
        const otpUsernameInput = document.getElementById("otp-username");
        const sendOtpBtn = document.getElementById("btn-send-otp");
        const otpUserHint = document.getElementById("otp-user-hint");
        const otpCodeInput = document.getElementById("otp-code");
        const otpSubmitBtn = document.getElementById("otp-submit-btn");
        const otpTimerSpan = document.getElementById("otp-timer");

        let countdownInterval = null;

        function startOtpTimer(seconds) {
            if (countdownInterval) clearInterval(countdownInterval);
            let remaining = seconds;

            if (sendOtpBtn) sendOtpBtn.disabled = true;
            if (otpTimerSpan) {
                otpTimerSpan.classList.remove("hidden");
                otpTimerSpan.textContent = `ارسال مجدد (${remaining}s)`;
            }

            countdownInterval = setInterval(() => {
                remaining--;
                if (remaining > 0) {
                    if (otpTimerSpan)
                        otpTimerSpan.textContent = `ارسال مجدد (${remaining}s)`;
                } else {
                    clearInterval(countdownInterval);
                    countdownInterval = null;
                    if (sendOtpBtn) sendOtpBtn.disabled = false;
                    if (otpTimerSpan) {
                        otpTimerSpan.classList.add("hidden");
                        otpTimerSpan.textContent = "";
                    }
                }
            }, 1000);
        }

        if (otpUsernameInput) {
            otpUsernameInput.addEventListener("focus", () => mood("typing"));
            otpUsernameInput.addEventListener("blur", () => {
                if (!otpCodeInput || !otpCodeInput.matches(":focus")) mood("idle");
            });
        }

        if (otpCodeInput) {
            otpCodeInput.addEventListener("focus", () => mood("typing"));
            otpCodeInput.addEventListener("blur", () => mood("idle"));
        }

        if (sendOtpBtn) {
            sendOtpBtn.addEventListener("click", async () => {
                hideAlert();
                const username = otpUsernameInput
                    ? otpUsernameInput.value.trim()
                    : "";

                if (!username) {
                    showAlert(
                        "لطفاً نام کاربری یا شماره همراه خود را وارد نمایید.",
                        "error",
                    );
                    if (otpUsernameInput) otpUsernameInput.focus();
                    mood("wrong");
                    return;
                }

                setButtonLoading(sendOtpBtn, true);
                mood("loading");

                try {
                    const res = await fetch("/api/otp/send", {
                        method: "POST",
                        headers: {"Content-Type": "application/json"},
                        body: JSON.stringify({username}),
                    });

                    const data = await res.json().catch(() => ({}));

                    if (res.ok && data.success) {
                        mood("idle");
                        let msg = data.message || "کد یکبار مصرف ارسال شد.";
                        if (data.debug_code) {
                            msg += ` (کد آزمایشی: ${data.debug_code})`;
                            if (otpCodeInput) otpCodeInput.value = data.debug_code;
                        }
                        showAlert(msg, "success");

                        if (otpUserHint && data.masked_phone) {
                            otpUserHint.textContent = `کد تایید به شماره ${data.masked_phone} ارسال شد.`;
                            otpUserHint.style.color = "#10b981";
                        }

                        if (otpCodeInput) {
                            otpCodeInput.disabled = false;
                            otpCodeInput.focus();
                        }
                        if (otpSubmitBtn) {
                            otpSubmitBtn.disabled = false;
                        }

                        startOtpTimer(data.cooldown_seconds || 60);
                    } else {
                        mood("wrong");
                        showAlert(
                            data.detail || data.message || "خطا در ارسال کد تایید.",
                            "error",
                        );
                    }
                } catch (err) {
                    mood("wrong");
                    showAlert(
                        "خطا در برقراری ارتباط با سرور. لطفاً مجدداً تلاش کنید.",
                        "error",
                    );
                } finally {
                    setButtonLoading(sendOtpBtn, false);
                }
            });
        }

        if (otpLoginForm) {
            otpLoginForm.addEventListener("submit", async (e) => {
                e.preventDefault();
                hideAlert();

                const username = otpUsernameInput
                    ? otpUsernameInput.value.trim()
                    : "";
                const otpCode = otpCodeInput ? otpCodeInput.value.trim() : "";
                const wantsurlInput =
                    document.getElementById("otp-wantsurl") ||
                    document.getElementById("wantsurl");

                if (!username) {
                    showAlert("لطفاً نام کاربری خود را وارد کنید.", "error");
                    if (otpUsernameInput) otpUsernameInput.focus();
                    mood("wrong");
                    return;
                }

                if (!otpCode || otpCode.length < 4) {
                    showAlert("لطفاً کد تایید ارسال‌شده را وارد کنید.", "error");
                    if (otpCodeInput) otpCodeInput.focus();
                    mood("wrong");
                    return;
                }

                setButtonLoading(otpSubmitBtn, true);
                mood("loading");

                const clientIdInput = otpLoginForm.querySelector(
                    "input[name='client_id']",
                );
                const redirectUriInput = otpLoginForm.querySelector(
                    "input[name='redirect_uri']",
                );
                const stateInput = otpLoginForm.querySelector(
                    "input[name='state']",
                );
                const scopeInput = otpLoginForm.querySelector(
                    "input[name='scope']",
                );

                const payload = {
                    username: username,
                    otp_code: otpCode,
                    wantsurl: wantsurlInput ? wantsurlInput.value : null,
                    client_id: clientIdInput ? clientIdInput.value : null,
                    redirect_uri: redirectUriInput ? redirectUriInput.value : null,
                    state: stateInput ? stateInput.value : null,
                    scope: scopeInput ? scopeInput.value : null,
                };

                try {
                    const res = await fetch("/api/otp/verify", {
                        method: "POST",
                        headers: {"Content-Type": "application/json"},
                        body: JSON.stringify(payload),
                    });

                    const data = await res.json().catch(() => ({}));

                    if (res.ok && data.success) {
                        mood("success");
                        showAlert(
                            "ورود با کد تایید موفقیت‌آمیز بود. در حال انتقال...",
                            "success",
                        );
                        setTimeout(() => {
                            window.location.href = data.redirect_url || "/";
                        }, 600);
                    } else {
                        mood("wrong");
                        showAlert(
                            data.detail ||
                            data.message ||
                            "کد تایید نامعتبر یا منقضی شده است.",
                            "error",
                        );
                        setButtonLoading(otpSubmitBtn, false);
                        if (otpCodeInput) {
                            otpCodeInput.select();
                            otpCodeInput.focus();
                        }
                    }
                } catch (err) {
                    mood("wrong");
                    showAlert(
                        "خطا در برقراری ارتباط با سرور. لطفاً مجدداً تلاش کنید.",
                        "error",
                    );
                    setButtonLoading(otpSubmitBtn, false);
                }
            });
        }

        // =========================================================================
        // مدیریت جستجو و مشاهده متن کامل اخبار
        // =========================================================================
        const searchInput = document.getElementById("newsSearch");
        const newsItems = document.querySelectorAll("#newsList .item");
        const newsDialog = document.getElementById("newsDialog");
        const newsDialogTitle = document.getElementById("newsDialogTitle");
        const newsDialogMeta = document.getElementById("newsDialogMeta");
        const newsDialogText = document.getElementById("newsDialogText");
        const newsDialogClose = document.getElementById("newsDialogClose");
        const newsDialogCloseBtn =
            document.getElementById("newsDialogCloseBtn");

        function filterNews() {
            const query = searchInput
                ? searchInput.value.trim().toLowerCase()
                : "";

            newsItems.forEach((item) => {
                const text = item.textContent.toLowerCase();
                if (!query || text.includes(query)) {
                    item.style.display = "";
                } else {
                    item.style.display = "none";
                }
            });
        }

        if (searchInput) {
            searchInput.addEventListener("input", filterNews);
        }

        newsItems.forEach((item) => {
            item.addEventListener("click", () => {
                if (!newsDialog) return;
                const h3 = item.querySelector("h3");
                const p = item.querySelector("p");
                const date = item.querySelector(".date");

                if (newsDialogTitle)
                    newsDialogTitle.textContent = h3 ? h3.textContent : "اطلاعیه";
                if (newsDialogMeta)
                    newsDialogMeta.textContent = date ? date.textContent : "";
                if (newsDialogText)
                    newsDialogText.textContent = p ? p.textContent : "";

                newsDialog.showModal();
            });
        });

        function closeNewsModal() {
            if (newsDialog && newsDialog.open) newsDialog.close();
        }

        if (newsDialogClose)
            newsDialogClose.addEventListener("click", closeNewsModal);
        if (newsDialogCloseBtn)
            newsDialogCloseBtn.addEventListener("click", closeNewsModal);
        if (newsDialog) {
            newsDialog.addEventListener("click", (e) => {
                if (e.target === newsDialog) closeNewsModal();
            });
        }
    });

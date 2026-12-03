
document.addEventListener("DOMContentLoaded", function () {

    // ==========================================
    // 1. THEME SWITCHING
    // ==========================================

    const themeToggle = document.getElementById("themeToggle");
    const themeIcon = document.getElementById("themeIcon");
    const html = document.documentElement;

    // Load saved theme. Default is dark.
    let savedTheme = "dark";

    try {
        savedTheme = localStorage.getItem("datus-theme") || "dark";
    } catch (error) {
        console.warn("Theme preference could not be loaded.");
    }

    function applyTheme(theme) {

        html.setAttribute("data-theme", theme);

        if (themeIcon) {

            if (theme === "dark") {

                // Sun icon
                themeIcon.innerHTML = `
                    <circle cx="12" cy="12" r="4"/>
                    <path d="M12 2v2m0 16v2
                    M4.93 4.93l1.42 1.42
                    m11.3 11.3 1.42 1.42
                    M2 12h2m16 0h2
                    M4.93 19.07l1.42-1.42
                    m11.3-11.3 1.42-1.42"/>
                `;

            } else {

                // Moon icon
                themeIcon.innerHTML = `
                    <path d="M20.5 14.5A8.5 8.5 0 0 1
                    9.5 3.5a8.5 8.5 0 1 0 11 11z"/>
                `;
            }
        }

        if (themeToggle) {
            themeToggle.setAttribute(
                "aria-label",
                theme === "dark"
                    ? "Switch to light mode"
                    : "Switch to dark mode"
            );

            themeToggle.setAttribute(
                "title",
                theme === "dark"
                    ? "Switch to light mode"
                    : "Switch to dark mode"
            );
        }
    }

    // Apply saved theme on page load
    applyTheme(savedTheme);

    if (themeToggle) {

        themeToggle.addEventListener("click", function () {

            const currentTheme = html.getAttribute("data-theme");

            const newTheme =
                currentTheme === "dark" ? "light" : "dark";

            applyTheme(newTheme);

            try {
                localStorage.setItem("datus-theme", newTheme);
            } catch (error) {
                console.warn("Theme preference could not be saved.");
            }

        });
    }


    // ==========================================
    // 2. NOTIFICATION DROPDOWN
    // ==========================================

    const notificationButton =
        document.getElementById("notificationButton");

    const notificationPanel =
        document.getElementById("notificationPanel");

    if (notificationButton && notificationPanel) {

        notificationButton.addEventListener("click", function (event) {

            event.stopPropagation();

            const isOpen = !notificationPanel.hidden;

            notificationPanel.hidden = isOpen;

            notificationButton.setAttribute(
                "aria-expanded",
                String(!isOpen)
            );

        });


        // Close dropdown when clicking outside
        document.addEventListener("click", function (event) {

            const clickedInside =
                notificationPanel.contains(event.target) ||
                notificationButton.contains(event.target);

            if (!clickedInside) {

                notificationPanel.hidden = true;

                notificationButton.setAttribute(
                    "aria-expanded",
                    "false"
                );

            }

        });


        // Close dropdown when pressing Escape
        document.addEventListener("keydown", function (event) {

            if (event.key === "Escape") {

                notificationPanel.hidden = true;

                notificationButton.setAttribute(
                    "aria-expanded",
                    "false"
                );

            }

        });

    }

});



    // ==========================================
    // 3. LOGIN PASSWORD VISIBILITY
    // ==========================================

    const passwordInput = document.getElementById("password");
    const passwordToggle = document.getElementById("passwordToggle");

    if (passwordInput && passwordToggle) {

        passwordToggle.addEventListener("click", function () {

            const isPassword = passwordInput.type === "password";

            passwordInput.type = isPassword ? "text" : "password";

            passwordToggle.setAttribute(
                "aria-label",
                isPassword ? "Hide password" : "Show password"
            );

            passwordToggle.setAttribute(
                "aria-pressed",
                String(isPassword)
            );

            passwordInput.focus();

        });

    }

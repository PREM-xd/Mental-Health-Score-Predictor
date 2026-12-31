(() => {
  "use strict";

  const links = [...document.querySelectorAll(".primary-nav [data-nav-section]")];
  if (!links.length) {
    return;
  }

  function setActiveSection(section) {
    links.forEach((link) => {
      const active = link.dataset.navSection === section;
      link.classList.toggle("is-active", active);
      if (active) {
        link.setAttribute(
          "aria-current",
          section === "unfiltered" ? "page" : "location",
        );
      } else {
        link.removeAttribute("aria-current");
      }
    });
  }

  const assessmentSection = document.getElementById("calculator");
  if (!assessmentSection) {
    setActiveSection("unfiltered");
    return;
  }

  function updateActiveSection() {
    const activeSection = assessmentSection.getBoundingClientRect().top
      <= Math.min(160, window.innerHeight * 0.35)
      ? "assessment"
      : "home";
    setActiveSection(activeSection);
  }

  links.forEach((link) => {
    link.addEventListener("click", () => {
      if (link.dataset.navSection === "home" || link.dataset.navSection === "assessment") {
        setActiveSection(link.dataset.navSection);
      }
    });
  });

  document.querySelectorAll('a[href="#calculator"]').forEach((link) => {
    link.addEventListener("click", () => setActiveSection("assessment"));
  });

  window.addEventListener("scroll", updateActiveSection, { passive: true });
  window.addEventListener("resize", updateActiveSection, { passive: true });
  window.addEventListener("hashchange", () => {
    if (location.hash === "#calculator") {
      setActiveSection("assessment");
    } else if (location.hash === "#hero") {
      setActiveSection("home");
    } else {
      updateActiveSection();
    }
  });

  if (location.hash === "#calculator") {
    setActiveSection("assessment");
  } else {
    updateActiveSection();
  }
})();

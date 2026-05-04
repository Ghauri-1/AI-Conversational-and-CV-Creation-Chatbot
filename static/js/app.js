/* ================================================================
 *  app.js — shared application JS, loaded once in _app_base.html
 *
 *  Contains:
 *    • Mobile sidebar open/close
 *    • CV modal open/close (openCV / closeCV)
 *    • SPA-like navigation  (spaNavigate)
 *    • Sidebar link interception (event delegation)
 * ================================================================ */

// ── Mobile sidebar ───────────────────────────────────────────────

function openMobileSidebar() {
    document.getElementById('sidebar').classList.add('mobile-open');
    document.getElementById('sidebar-backdrop').classList.add('visible');
    document.body.style.overflow = 'hidden';
}

function closeMobileSidebar() {
    document.getElementById('sidebar').classList.remove('mobile-open');
    document.getElementById('sidebar-backdrop').classList.remove('visible');
    document.body.style.overflow = '';
}

// ── CV Modal ─────────────────────────────────────────────────────

function shouldUseChatSplitPreview() {
    return window.matchMedia('(min-width: 901px)').matches
        && Boolean(document.querySelector('.chat-main'))
        && typeof window.openChatSplitPreview === 'function';
}

function openCV(e, options = {}) {
    if (e && typeof e.preventDefault === 'function') e.preventDefault();
    const forceOpen = Boolean(options && options.forceOpen);
    const resolveCvConversationId = () => {
        if (window.currentConvId) return window.currentConvId;

        const activeConv = document.querySelector('.sidebar-conv-wrap.active[data-conv-id]');
        if (activeConv?.dataset?.convId) return activeConv.dataset.convId;

        const firstConv = document.querySelector('.sidebar-conv-wrap[data-conv-id]');
        if (firstConv?.dataset?.convId) return firstConv.dataset.convId;

        return null;
    };

    const resolvedConvId = resolveCvConversationId();
    if (!resolvedConvId) {
        if (typeof showCVDownloadStatus === 'function') {
            showCVDownloadStatus('No chat CV found yet. Start a chat to build one first.', 'error', 3500);
        } else {
            alert('No chat CV found yet. Start a chat to build one first.');
        }
        return;
    }

    window.currentConvId = resolvedConvId;

    const frame = document.getElementById('cvFrame');
    const cvUrlObj = new URL(window.CV_BASE_URL, window.location.origin);
    cvUrlObj.searchParams.set('conv_id', resolvedConvId);
    const perfMode = (typeof window.getCVPerfMode === 'function') ? window.getCVPerfMode() : 'fast';
    cvUrlObj.searchParams.set('perf', perfMode === 'high' ? 'high' : 'fast');
    // Prevent stale iframe HTML after template/style updates.
    cvUrlObj.searchParams.set('ts', Date.now().toString());
    const cvUrl = cvUrlObj.toString();

    if (shouldUseChatSplitPreview()) {
        const chatMain = document.querySelector('.chat-main');
        const splitIsOpen = Boolean(chatMain && chatMain.classList.contains('with-cv-preview'));
        if (splitIsOpen && !forceOpen && typeof window.closeChatSplitPreview === 'function') {
            window.closeChatSplitPreview(true);
            return;
        }
        const opened = window.openChatSplitPreview(cvUrl);
        if (opened) return;
    }

    if (typeof showCVLoading === 'function') showCVLoading();
    frame.src = cvUrl;
    const modal = document.getElementById('cvModal');
    modal.classList.add('open');
    document.body.style.overflow = 'hidden';
}

function closeCV() {
    if (typeof window.closeChatSplitPreview === 'function') {
        const wasOpen = window.closeChatSplitPreview();
        if (wasOpen) return;
    }
    const modal = document.getElementById('cvModal');
    modal.classList.remove('open');
    document.body.style.overflow = '';
}

document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closeCV();
});

// ── SPA Navigation ───────────────────────────────────────────────

// Capture the initial URL so popstate can navigate back to the first page
history.replaceState({ url: window.location.href }, '', window.location.href);

function syncHeadStylesheets(nextDoc) {
    const currentHrefs = new Set(
        [...document.querySelectorAll('head link[rel="stylesheet"][href]')]
            .map(link => new URL(link.getAttribute('href'), window.location.origin).href)
    );

    const desiredLinks = [...nextDoc.querySelectorAll('head link[rel="stylesheet"][href]')];
    const pending = [];
    for (const link of desiredLinks) {
        const href = link.getAttribute('href');
        const absHref = new URL(href, window.location.origin).href;
        if (!currentHrefs.has(absHref)) {
            const newLink = document.createElement('link');
            newLink.rel = 'stylesheet';
            newLink.href = href;
            const p = new Promise(resolve => {
                newLink.onload = resolve;
                newLink.onerror = resolve; // resolve anyway so navigation isn't blocked
            });
            document.head.appendChild(newLink);
            pending.push(p);
        }
    }
    return Promise.all(pending);
}

async function spaNavigate(url) {
    const content = document.getElementById('page-content');
    if (!content) { window.location.href = url; return; }

    // For chat navigations show a skeleton immediately instead of a blank/dimmed screen
    const isChatUrl = /\/dashboard\/chat\//.test(url) || url === '/dashboard/chat';
    if (isChatUrl) {
        content.style.opacity = '';
        content.style.pointerEvents = 'none';
        content.innerHTML = `
                <main class="chat-main">
                    <div class="chat-topbar" style="height:57px;flex-shrink:0;border-bottom:1px solid #e4e6ea;display:flex;align-items:center;justify-content:space-between;padding:0 16px;">
                        <div style="display:flex;align-items:center;gap:10px;min-width:0;">
                            <div class="skel" style="width:26px;height:26px;border-radius:8px;background:#e8ebf0;"></div>
                            <div class="skel" style="width:180px;max-width:45vw;height:12px;border-radius:999px;background:#e8ebf0;"></div>
                        </div>
                        <div style="display:flex;align-items:center;gap:8px;">
                            <div class="skel" style="width:30px;height:30px;border-radius:8px;background:#e8ebf0;"></div>
                            <div class="skel" style="width:30px;height:30px;border-radius:8px;background:#e8ebf0;"></div>
                        </div>
                    </div>
          <div class="chat-workspace">
            <section class="chat-column">
              <div class="chat-messages-wrap">
                <div class="chat-messages">
                  <div class="chat-skeleton-wrap">
                    <div class="chat-skeleton-row assistant">
                      <div class="skel skel-bubble long"></div>
                      <div class="skel skel-bubble mid"></div>
                    </div>
                    <div class="chat-skeleton-row user">
                      <div class="skel skel-bubble wide"></div>
                    </div>
                    <div class="chat-skeleton-row assistant">
                      <div class="skel skel-bubble mid"></div>
                      <div class="skel skel-bubble long"></div>
                      <div class="skel skel-bubble short"></div>
                    </div>
                    <div class="chat-skeleton-row user">
                      <div class="skel skel-bubble short"></div>
                    </div>
                  </div>
                </div>
              </div>
                            <div class="chat-input-bar" style="min-height:72px;display:flex;align-items:center;padding:10px 16px;border-top:1px solid #e7eaf0;background:#fff;">
                                <div style="display:flex;align-items:center;gap:10px;width:100%;">
                                    <div class="skel" style="flex:1;height:40px;border-radius:999px;background:#e8ebf0;"></div>
                                    <div class="skel" style="width:40px;height:40px;border-radius:999px;background:#e8ebf0;"></div>
                                </div>
                            </div>
            </section>
          </div>
        </main>`;
    } else {
        content.style.opacity = '0.55';
        content.style.pointerEvents = 'none';
    }

    try {
        const res = await fetch(url, {
            headers: { 'X-SPA': '1', 'X-Requested-With': 'XMLHttpRequest' },
            credentials: 'same-origin',
        });

        if (res.status === 401) { window.location.href = '/login'; return; }
        if (!res.ok || !res.headers.get('content-type')?.includes('text/html')) {
            window.location.href = url;
            return;
        }

        const html = await res.text();
        const parser = new DOMParser();
        const doc = parser.parseFromString(html, 'text/html');
        const newContent = doc.getElementById('page-content');

        if (!newContent) { window.location.href = url; return; }

        // Ensure any page-specific styles in <head> are loaded before swapping content.
        await syncHeadStylesheets(doc);

        // Pull out <script> tags before swapping (innerHTML won't execute them)
        const scripts = [...newContent.querySelectorAll('script')];
        scripts.forEach(s => s.remove());

        // Swap the content area
        content.innerHTML = newContent.innerHTML;
        const newPage = newContent.dataset.page || '';
        content.dataset.page = newPage;

        // ── Update sidebar nav active state ──────────────────────────
        document.querySelectorAll('.sidebar-nav-item[data-page]').forEach(el => el.classList.remove('active'));
        const activeNavItem = document.querySelector(`.sidebar-nav-item[data-page="${newPage}"]`);
        if (activeNavItem) activeNavItem.classList.add('active');

        // ── Update active conversation highlight ─────────────────────
        document.querySelectorAll('.sidebar-conv-wrap').forEach(el => el.classList.remove('active'));
        const convMatch = url.match(/\/dashboard\/chat\/([^/?#]+)/);
        if (convMatch) {
            const wrap = document.querySelector(`.sidebar-conv-wrap[data-conv-id="${convMatch[1]}"]`);
            if (wrap) wrap.classList.add('active');
        }

        // ── Update document title & browser URL ──────────────────────
        document.title = doc.title;
        history.pushState({ url }, '', url);

        // ── Refresh CV sidebar label for active chat ──────────────────
        if (typeof refreshLatestCVSourceLabels === 'function') refreshLatestCVSourceLabels();

        // ── Execute page-specific scripts ────────────────────────────
        for (const s of scripts) {
            const el = document.createElement('script');
            el.textContent = s.textContent;
            document.head.appendChild(el);
            el.remove();
        }

        // ── Re-initialise Lucide icons ───────────────────────────────
        lucide.createIcons();

    } catch (err) {
        console.error('[spa] Navigation failed:', err);
        window.location.href = url;
    } finally {
        content.style.opacity = '';
        content.style.pointerEvents = '';
    }
}

// Handle browser back / forward buttons
window.addEventListener('popstate', function (e) {
    const url = e.state?.url || window.location.href;
    spaNavigate(url);
});

// ── Intercept sidebar link clicks ────────────────────────────────

document.addEventListener('click', function (e) {
    // Sidebar nav items (Dashboard, Chat, etc.)
    const navItem = e.target.closest('.sidebar-nav-item');
    if (navItem && !navItem.classList.contains('sidebar-nav-item--disabled')) {
        const href = navItem.getAttribute('href');
        if (href && href !== '#' && !href.startsWith('javascript:')) {
            e.preventDefault();
            if (window.innerWidth <= 900) closeMobileSidebar();
            spaNavigate(href);
            return;
        }
    }

    // Sidebar conversation links
    const convItem = e.target.closest('.sidebar-conv-item');
    if (convItem) {
        const href = convItem.getAttribute('href');
        if (href && !href.startsWith('javascript:')) {
            e.preventDefault();
            if (window.innerWidth <= 900) closeMobileSidebar();
            spaNavigate(href);
            return;
        }
    }
});

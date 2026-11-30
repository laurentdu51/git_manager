function toggleTheme() {
    const html = document.documentElement;
    const current = html.getAttribute('data-theme');
    const next = current === 'light' ? 'dark' : 'light';
    html.setAttribute('data-theme', next === 'dark' ? '' : 'light');
    localStorage.setItem('theme', next);
}

function toggleAllPushLogDetails(open) {
    document.querySelectorAll('details.log-output').forEach(el => el.open = open);
}

(function() {
    const saved = localStorage.getItem('theme');
    if (saved === 'light') document.documentElement.setAttribute('data-theme', 'light');
})();

(function() {
    const currentPath = window.location.pathname;
    fetch('/api/repos/ids/')
        .then(r => r.json())
        .then(data => {
            if (!data.repos || data.repos.length === 0) return;
            const container = document.getElementById('nav-repos-sub');
            container.innerHTML = data.repos.map(repo => {
                const url = `/repos/${repo.id}/`;
                const isActive = currentPath === url || currentPath.startsWith(url);
                return `<a href="${url}" class="${isActive ? 'active-sub' : ''}">· ${repo.name}</a>`;
            }).join('');
        })
        .catch(() => {});
})();

// ── Tree view ─────────────────────────────────────────────────────

function loadTree(pk, path, container) {
    container = container || document.getElementById('git-tree');
    if (!container) return;
    container.innerHTML = '<div class="tree-loader">Chargement…</div>';
    fetch(`/repos/${pk}/tree/?path=${encodeURIComponent(path)}`)
        .then(r => r.json())
        .then(data => {
            if (data.error) {
                container.innerHTML = `<div class="tree-loader" style="color:var(--danger)">${data.error}</div>`;
                return;
            }
            renderTree(data.entries, path, container, pk);
        })
        .catch(() => {
            container.innerHTML = '<div class="tree-loader" style="color:var(--danger)">Erreur de chargement</div>';
        });
}

function renderTree(entries, currentPath, container, pk) {
    if (!entries || entries.length === 0) {
        container.innerHTML = '<div class="tree-empty">Dossier vide</div>';
        return;
    }
    var html = '<div class="tree-list">';
    for (var i = 0; i < entries.length; i++) {
        var e = entries[i];
        var isDir = e.type === 'tree';
        var icon = isDir
            ? '<svg class="icon" aria-hidden="true"><use href="#i-folder"></use></svg>'
            : '<svg class="icon" aria-hidden="true"><use href="#i-file"></use></svg>';
        var cls = isDir ? 'tree-dir' : 'tree-file';
        var sizeStr = '';
        if (e.size && e.size !== '-' && !isDir) {
            sizeStr = ' <span class="tree-size">' + formatSize(parseInt(e.size, 10)) + '</span>';
        }
        if (isDir) {
            html += '<div class="tree-item ' + cls + '" data-path="' + escapeHtml(e.path) + '" onclick="toggleTreeDir(' + pk + ',\'' + escapeJs(e.path) + '\', this)">'
                + '<span class="tree-toggle">' + svgIcon('chevron') + '</span> '
                + icon + ' ' + escapeHtml(e.name) + '</div>';
        } else {
            html += '<div class="tree-item ' + cls + '">'
                + '<span class="tree-toggle tree-toggle-spacer"></span> '
                + icon + ' ' + escapeHtml(e.name) + sizeStr + '</div>';
        }
    }
    html += '</div>';
    container.innerHTML = html;
}

function toggleTreeDir(pk, path, el) {
    var parent = el.classList.contains('tree-item') ? el : el.parentElement;
    if (!parent) return;
    var toggleEl = parent.querySelector('.tree-toggle');
    if (parent.classList.contains('tree-open')) {
        parent.classList.remove('tree-open');
        var sub = parent.querySelector('.tree-sub');
        if (sub) sub.remove();
        if (toggleEl) toggleEl.innerHTML = svgIcon('chevron');
        return;
    }
    if (toggleEl) toggleEl.innerHTML = svgIcon('chevron-down');
    parent.classList.add('tree-open');
    var sub = document.createElement('div');
    sub.className = 'tree-sub';
    sub.innerHTML = '<div class="tree-loader">Chargement…</div>';
    sub.addEventListener('click', function(ev) { ev.stopPropagation(); });
    parent.appendChild(sub);
    fetch(`/repos/${pk}/tree/?path=${encodeURIComponent(path)}`)
        .then(r => r.json())
        .then(data => {
            if (data.error) {
                sub.innerHTML = '<div class="tree-loader" style="color:var(--danger)">' + data.error + '</div>';
                return;
            }
            renderTree(data.entries, path, sub, pk);
        })
        .catch(() => {
            sub.innerHTML = '<div class="tree-loader" style="color:var(--danger)">Erreur</div>';
        });
}

function formatSize(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1048576) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / 1048576).toFixed(1) + ' MB';
}

function escapeHtml(s) {
    return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function escapeJs(s) {
    return String(s).replace(/\\/g,'\\\\').replace(/'/g,"\\'").replace(/"/g,'\\"')
        .replace(/\n/g,'\\n').replace(/\r/g,'\\r');
}

(function() {
    var treeEl = document.getElementById('git-tree');
    if (treeEl) {
        var pk = treeEl.getAttribute('data-pk');
        if (pk) loadTree(pk, '.');
    }
})();

// ── Remote actions (détail d'un dépôt) ────────────────────────────

function getCookie(name) {
    var match = document.cookie.match(new RegExp('(^|; )' + name + '=([^;]+)'));
    return match ? decodeURIComponent(match[2]) : '';
}

function svgIcon(name) {
    return '<svg class="icon" aria-hidden="true"><use href="#i-' + name + '"></use></svg>';
}

function showToast(message, type) {
    var box = document.getElementById('toasts');
    if (!box) {
        box = document.createElement('div');
        box.id = 'toasts';
        box.className = 'toasts';
        document.body.appendChild(box);
    }
    var toast = document.createElement('div');
    toast.className = 'toast ' + (type === 'error' ? 'toast-error' : 'toast-success');
    toast.innerHTML = svgIcon(type === 'error' ? 'close-circle' : 'check-circle')
        + '<span class="toast-message"></span>';
    toast.querySelector('.toast-message').textContent = message;
    box.appendChild(toast);
    setTimeout(function() { toast.remove(); }, 4500);
}

function reloadWithToast(message, type) {
    try {
        sessionStorage.setItem('gitManagerToast',
            JSON.stringify({message: message, type: type}));
    } catch (e) { /* stockage indisponible */ }
    location.reload();
}

function showRemoteResult(pk, success, message) {
    var details = document.getElementById('tr-' + pk);
    var output = document.getElementById('to-' + pk);
    if (!details || !output) return;
    details.style.display = 'block';
    output.style.color = success ? 'var(--accent)' : 'var(--danger)';
    output.textContent = message;
}

async function postRemoteAction(button) {
    var action = button.dataset.remoteAction;
    var pk = button.dataset.pk;
    var name = button.dataset.name;
    var originalHTML = button.innerHTML;
    button.disabled = true;
    button.innerHTML = svgIcon('sync');
    try {
        var response = await fetch('/remotes/' + pk + '/' + action + '/', {
            method: 'POST',
            headers: {'X-CSRFToken': getCookie('csrftoken')}
        });
        var data = await response.json().catch(function() { return {}; });
        if (!response.ok) {
            if (response.status === 401 || response.status === 403) {
                throw new Error('Session expirée, reconnectez-vous');
            }
            throw new Error(data.error || data.output || 'HTTP ' + response.status);
        }
        if (data.success === false) {
            throw new Error(data.error || data.output || 'Échec de l’action');
        }
        if (action === 'test') {
            showRemoteResult(pk, true, data.output || 'Connexion OK');
            showToast('Connexion ' + name + ' OK', 'success');
        } else {
            var verb = action === 'fetch' ? 'Fetch' : 'Pull';
            reloadWithToast(verb + ' ' + name + ' réussi', 'success');
            return;
        }
    } catch (error) {
        var message = error.message || 'Erreur réseau';
        showRemoteResult(pk, false, message);
        showToast(action + ' ' + name + ' : ' + message, 'error');
    } finally {
        button.innerHTML = originalHTML;
        button.disabled = false;
    }
}

document.addEventListener('click', function(event) {
    var button = event.target.closest('[data-remote-action]');
    if (button) postRemoteAction(button);
});

// Onglets génériques (Docker / kubectl dans le bloc SSH).
document.addEventListener('click', function(event) {
    var tab = event.target.closest('[data-tab]');
    if (!tab) return;
    var group = tab.getAttribute('data-tabs');
    var name = tab.getAttribute('data-tab');
    document.querySelectorAll('[data-tabs="' + group + '"].tab').forEach(function(el) {
        el.classList.toggle('active', el === tab);
    });
    document.querySelectorAll('[data-tabs="' + group + '"].tab-panel').forEach(function(el) {
        el.classList.toggle('active', el.getAttribute('data-panel') === name);
    });
});

(function() {
    var pending;
    try { pending = sessionStorage.getItem('gitManagerToast'); } catch (e) { return; }
    if (!pending) return;
    try {
        sessionStorage.removeItem('gitManagerToast');
        var toast = JSON.parse(pending);
        showToast(toast.message, toast.type);
    } catch (e) { /* toast ignoré */ }
})();

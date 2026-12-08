// ── Toast & Prompt system ───────────────────────────────────────
(function () {
    // Toast container
    const tc = document.createElement('div');
    tc.id = 'toast-container';
    tc.className = 'fixed top-4 right-4 z-[9999] flex flex-col gap-2 pointer-events-none';
    document.body.appendChild(tc);

    // Prompt overlay
    const html = `
        <div id="prompt-overlay" class="hidden fixed inset-0 z-[9998] flex items-center justify-center bg-black/30 dark:bg-black/50 backdrop-blur-sm smooth--trans">
            <div class="bg-white/95 dark:bg-gray-800/95 backdrop-blur-md rounded-2xl shadow-2xl border border-white/20 dark:border-gray-700/50 w-full max-w-md mx-4 overflow-visible">
                <div class="px-6 pt-5 pb-2">
                    <h3 id="prompt-title" class="text-lg font-semibold text-gray-800 dark:text-gray-100"></h3>
                </div>
                <div class="px-6 pb-2">
                    <div class="relative">
                        <input id="prompt-input" type="text" class="w-full h-10 pl-4 pr-10 text-sm rounded-xl border border-gray-200 dark:border-gray-600 bg-gray-50 dark:bg-gray-700 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-400/50 focus:border-blue-400 smooth--trans" placeholder="" autocomplete="off" />
                        <input id="prompt-input2" type="password" class="hidden w-full h-10 pl-4 pr-10 text-sm rounded-xl border border-gray-200 dark:border-gray-600 bg-gray-50 dark:bg-gray-700 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-400/50 focus:border-blue-400 smooth--trans mt-2" placeholder="" autocomplete="off" />
                        <div id="prompt-suggestions" class="hidden absolute left-0 right-0 top-full mt-1 bg-white dark:bg-gray-700 border border-gray-200 dark:border-gray-600 rounded-xl shadow-lg max-h-40 overflow-y-auto z-50"></div>
                    </div>
                </div>
                <div class="flex justify-end gap-2 px-6 py-4">
                    <button id="prompt-cancel" class="px-5 py-2 text-sm font-medium rounded-xl text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700 smooth--trans">取消</button>
                    <button id="prompt-confirm" class="px-5 py-2 text-sm font-semibold rounded-xl bg-blue-500 hover:bg-blue-600 text-white shadow-md shadow-blue-500/20 smooth--trans">确认</button>
                </div>
            </div>
        </div>`;
    document.body.insertAdjacentHTML('beforeend', html);
})();

const ICONS = {
    success: '<svg class="w-5 h-5 text-emerald-500" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>',
    error: '<svg class="w-5 h-5 text-red-500" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z"/></svg>',
    info: '<svg class="w-5 h-5 text-blue-500" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11.25 11.25l.041-.02a.75.75 0 011.063.852l-.708 2.836a.75.75 0 001.063.853l.041-.021M21 12a9 9 0 11-18 0 9 9 0 0118 0zm-9-3.75h.008v.008H12V8.25z"/></svg>',
    warning: '<svg class="w-5 h-5 text-amber-500" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z"/></svg>',
    loading: '<svg class="animate-spin w-5 h-5 text-blue-500" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"><circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle><path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path></svg>'
};

var TOAST_MAX = 5;

function showToast(message, type, opts) {
    type = type || 'info';
    opts = opts || {};
    var isPersistent = opts.persistent || false;
    var duration = opts.duration || 3000;
    var toastId = opts.id || null;
    var container = document.getElementById('toast-container');

    // Update existing toast in-place when replace is true
    if (toastId && opts.replace) {
        var existing = container.querySelector('[data-toast-id="' + toastId + '"]');
        if (existing) {
            // Clear old timer
            if (existing._removeTimer) { clearTimeout(existing._removeTimer); existing._removeTimer = null; }
            // Update body content (icon + message + close button)
            var newCloseBtn = type === 'loading' ? '' :
                '<button class="text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 smooth--trans flex-shrink-0" onclick="var t=this.closest(\'.toast-item\');if(t){t.classList.add(\'animate-slide-out\');setTimeout(function(){t.remove();},300);}"><svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/></svg></button>';
            var bodyEl = existing.querySelector('.flex.items-center');
            if (bodyEl) bodyEl.innerHTML = (ICONS[type] || ICONS.info) + '<span class="text-base text-gray-700 dark:text-gray-200 flex-1">' + message + '</span>' + newCloseBtn;
            // Reset progress bar with new duration
            var dur = opts.duration || 3000;
            var pb = existing.querySelector('.toast-progress-bar');
            if (pb) {
                pb.style.transition = 'none';
                pb.style.width = '100%';
                requestAnimationFrame(function () {
                    pb.style.transition = 'width ' + (dur / 1000) + 's linear';
                    pb.style.width = '0%';
                });
            }
            // Set auto-dismiss if not persistent
            if (!isPersistent) {
                existing._removeTimer = setTimeout(function () {
                    if (existing.parentElement) {
                        existing.classList.add('animate-slide-out');
                        setTimeout(function () { if (existing.parentElement) existing.remove(); }, 300);
                    }
                }, dur);
            }
            return existing;
        }
    }

    // Enforce max toasts — remove oldest non-loading toast first
    var allToasts = container.querySelectorAll('.toast-item');
    while (allToasts.length >= TOAST_MAX) {
        var toRemove = null;
        for (var i = 0; i < allToasts.length; i++) {
            if (allToasts[i].querySelector('.toast-progress-bar')) {
                toRemove = allToasts[i];
                break;
            }
        }
        if (!toRemove) toRemove = allToasts[0];
        toRemove.classList.add('animate-slide-out');
        setTimeout(function (el) { return function () { if (el.parentElement) el.remove(); }; }(toRemove), 300);
        allToasts = container.querySelectorAll('.toast-item');
    }

    var toast = document.createElement('div');
    toast.className = 'toast-item pointer-events-auto flex flex-col rounded-xl bg-white/95 dark:bg-gray-800/95 backdrop-blur-md border border-gray-200/60 dark:border-gray-700/60 shadow-lg shadow-black/5 max-w-md overflow-hidden';
    if (toastId) toast.setAttribute('data-toast-id', toastId);

    var iconHTML = ICONS[type] || ICONS.info;
    var closeBtn = type === 'loading' ? '' :
        '<button class="text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 smooth--trans flex-shrink-0" onclick="var t=this.closest(\'.toast-item\');if(t){t.classList.add(\'animate-slide-out\');setTimeout(function(){t.remove();},300);}"><svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/></svg></button>';
    var body = document.createElement('div');
    body.className = 'flex items-center gap-3 px-5 py-4';
    body.innerHTML = iconHTML + '<span class="text-base text-gray-700 dark:text-gray-200 flex-1">' + message + '</span>' + closeBtn;
    toast.appendChild(body);

    var progressBar = null;
    var removeTimer = null;
    var remainingTime = duration;
    var startTime = Date.now();

    function removeToast() {
        if (!toast.parentElement) return;
        toast.classList.add('animate-slide-out');
        setTimeout(function () { if (toast.parentElement) toast.remove(); }, 300);
    }

    if (!isPersistent) {
        progressBar = document.createElement('div');
        progressBar.className = 'toast-progress-bar';
        toast.appendChild(progressBar);
        // Use CSS transition instead of animation — enables clean pause/resume
        progressBar.style.transition = 'width ' + (duration / 1000) + 's linear';
        requestAnimationFrame(function () {
            progressBar.style.width = '0%';
        });

        removeTimer = setTimeout(removeToast, duration);
        toast._removeTimer = removeTimer;

        toast.addEventListener('mouseenter', function () {
            var cw = parseFloat(getComputedStyle(progressBar).width);
            var tw = parseFloat(getComputedStyle(toast).width);
            var pct = tw > 0 ? (cw / tw) * 100 : 100;
            progressBar.style.transition = 'none';
            progressBar.style.width = pct + '%';
            if (removeTimer) clearTimeout(removeTimer);
            toast._removeTimer = null;
            remainingTime = Math.max(0, duration - (Date.now() - startTime));
        });

        toast.addEventListener('mouseleave', function () {
            startTime = Date.now();
            duration = remainingTime;
            removeTimer = setTimeout(removeToast, remainingTime);
            toast._removeTimer = removeTimer;
            progressBar.style.transition = 'width ' + (remainingTime / 1000) + 's linear';
            requestAnimationFrame(function () {
                progressBar.style.width = '0%';
            });
        });
    }

    container.appendChild(toast);
    return toast;
}

let _promptResolve = null;

function showPrompt(title, options, callback) {
    options = options || {};
    var overlay = document.getElementById('prompt-overlay');
    var titleEl = document.getElementById('prompt-title');
    var input = document.getElementById('prompt-input');
    var input2 = document.getElementById('prompt-input2');
    var suggestions = document.getElementById('prompt-suggestions');
    var confirmBtn = document.getElementById('prompt-confirm');
    var cancelBtn = document.getElementById('prompt-cancel');

    titleEl.textContent = title;
    input.value = options.defaultValue || '';
    input.placeholder = options.placeholder || '';
    input.type = options.inputType || 'text';
    suggestions.innerHTML = '';
    suggestions.classList.add('hidden');

    // Second field (optional)
    var hasSecond = !!(options.secondField);
    if (hasSecond) {
        input2.classList.remove('hidden');
        input2.value = options.secondField.defaultValue || '';
        input2.placeholder = options.secondField.placeholder || '';
        input2.type = options.secondField.type || 'text';
    } else {
        input2.classList.add('hidden');
        input2.value = '';
    }

    overlay.classList.remove('hidden');
    setTimeout(function () { input.focus(); }, 100);

    // Autocomplete
    if (options.suggestions && options.suggestions.length > 0) {
        var names = options.suggestions;
        var showCreateIfNew = options.showCreateIfNew || false;
        var createLabel = options.createLabel || '创建';
        var filterFn = function () {
            var val = input.value.trim();
            var valLower = val.toLowerCase();
            var filtered = names.filter(function (n) { return n.toLowerCase().includes(valLower); });
            suggestions.innerHTML = '';

            if (val) {
                if (filtered.length > 0) {
                    suggestions.classList.remove('hidden');
                    filtered.forEach(function (name) {
                        var div = document.createElement('div');
                        div.className = 'px-4 py-2 text-sm cursor-pointer hover:bg-gray-100 dark:hover:bg-gray-600 smooth--trans text-gray-800 dark:text-gray-200';
                        div.textContent = name;
                        div.onclick = function () {
                            input.value = name;
                            suggestions.classList.add('hidden');
                            confirm();
                        };
                        suggestions.appendChild(div);
                    });
                }

                // Show "create new" option when input doesn't exactly match any existing name
                if (showCreateIfNew && names.indexOf(val) === -1) {
                    suggestions.classList.remove('hidden');
                    var createDiv = document.createElement('div');
                    createDiv.className = 'px-4 py-2 text-sm cursor-pointer hover:bg-blue-50 dark:hover:bg-blue-900/30 smooth--trans text-gray-700 dark:text-white font-medium border-t border-gray-100 dark:border-gray-600 bg-white dark:bg-gray-700';
                    createDiv.textContent = '+ ' + createLabel + ' “' + val + '”';
                    createDiv.onclick = function () {
                        input.value = val;
                        suggestions.classList.add('hidden');
                        confirm();
                    };
                    // Insert at top if there were matches, otherwise as the only item
                    if (filtered.length > 0) {
                        suggestions.appendChild(createDiv);
                    } else {
                        suggestions.appendChild(createDiv);
                    }
                }

                if (suggestions.children.length === 0) {
                    suggestions.classList.add('hidden');
                }
            } else {
                suggestions.classList.add('hidden');
            }
        };
        input.addEventListener('input', filterFn);
        input.addEventListener('focus', filterFn);
    }

    var cleanup = function () {
        overlay.classList.add('hidden');
        input.value = '';
        input2.value = '';
        input2.classList.add('hidden');
        suggestions.innerHTML = '';
        suggestions.classList.add('hidden');
    };

    var confirm = function () {
        if (hasSecond) {
            var result = { value: input.value.trim(), secondValue: input2.value };
            cleanup();
            if (callback) callback(result);
        } else {
            var val = input.value.trim();
            cleanup();
            if (callback) callback(val);
        }
    };

    confirmBtn.onclick = confirm;
    cancelBtn.onclick = function () {
        cleanup();
        if (callback) callback(null);
    };

    input.onkeydown = function (e) {
        if (e.key === 'Enter') { e.preventDefault(); confirm(); }
        if (e.key === 'Escape') { e.preventDefault(); cancelBtn.click(); }
    };

    input2.onkeydown = function (e) {
        if (e.key === 'Enter') { e.preventDefault(); confirm(); }
        if (e.key === 'Escape') { e.preventDefault(); cancelBtn.click(); }
    };

    overlay.onclick = function (e) {
        if (e.target === overlay) cancelBtn.click();
    };
}

function showConfirm(message, callback) {
    var overlay = document.getElementById('prompt-overlay');
    var titleEl = document.getElementById('prompt-title');
    var input = document.getElementById('prompt-input');
    var suggestions = document.getElementById('prompt-suggestions');
    var confirmBtn = document.getElementById('prompt-confirm');
    var cancelBtn = document.getElementById('prompt-cancel');

    titleEl.textContent = message;
    input.classList.add('hidden');
    suggestions.classList.add('hidden');
    overlay.classList.remove('hidden');

    var cleanup = function () {
        overlay.classList.add('hidden');
        input.classList.remove('hidden');
    };

    confirmBtn.onclick = function () { cleanup(); if (callback) callback(true); };
    cancelBtn.onclick = function () { cleanup(); if (callback) callback(false); };

    document.onkeydown = function (e) {
        if (e.key === 'Escape') { e.preventDefault(); cancelBtn.click(); }
        if (e.key === 'Enter') { e.preventDefault(); confirmBtn.click(); }
    };

    overlay.onclick = function (e) {
        if (e.target === overlay) cancelBtn.click();
    };
}

function toggleDarkMode() {
    document.documentElement.classList.toggle('dark');

    fetch('/toggle_darkmode', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        }
    })
        .then(response => response.json())
        .then(data => {
            console.log('Dark mode is now:', data.darkmode);
        })
        .catch(error => {
            console.error('Error:', error);
        });
}

//添加标签到搜索框
function addTag(seltags) {
    const input = document.getElementById('tags');
    if (input.value !== '' && input.value[input.value.length - 1] !== ',') {
        input.value += ',';
    }
    input.value += seltags;
    toggleClearIcon();
    input.focus();
}

document.getElementById('searchForm').addEventListener('submit', function (event) {
    event.preventDefault(); // 阻止默认提交

    // 获取搜索词
    const searchTerm = document.getElementById('tags').value.trim();
    if (!searchTerm) return; // 如果搜索词为空，不跳转

    // 获取复选框状态
    const exactMatch = document.getElementById('exact_match').checked;
    const nlpMatch = document.getElementById('nlp_match').checked;
    const submitButton = this.querySelector('button[type="submit"]');
    if (nlpMatch) {
        const submitButton = this.querySelector('button[type="submit"]');
        submitButton.innerHTML = `
            <svg class="animate-spin w-5 text-gray-800" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24">
                <circle class="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>
                <path class="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
            </svg>
        `;
        submitButton.disabled = true;
        const loadingText = document.createElement('div');
        loadingText.id = 'nlp-loading';
        loadingText.className = 'w-full text-center mt-2 text-sm text-gray-700 dark:text-gray-200';
        loadingText.textContent = '正在处理自然语言搜索，这可能需要一些时间...';

        // 插入到搜索容器底部（搜索框外部）
        const searchContainer = document.getElementById('searchContainer');
        searchContainer.appendChild(loadingText);
    }
    // 构建查询参数
    const params = new URLSearchParams();
    params.append('tags', searchTerm);
    if (exactMatch) params.append('exact_match', 'on');
    if (nlpMatch) params.append('nlp_match', 'on');

    // 跳转到目标 URL（如 /search?tags=xxx&exact_match=on&nlp_match=on）
    window.location.href = `/search/?${params.toString()}`;
});
function toggleClearIcon() {
    const input = document.getElementById('tags');
    const clearIcon = document.getElementById('clear-icon');
    if (input.value.trim() !== '') {
        clearIcon.classList.remove('hidden'); // 显示清除图标
    } else {
        clearIcon.classList.add('hidden'); // 隐藏清除图标
    }
}

window.onload = function () {
    // 在页面加载时检查输入框是否为空
    toggleClearIcon();
};
function clearInput() {
    const input = document.getElementById('tags');
    input.value = ''; // 清空输入框
    toggleClearIcon(); // 更新清除图标的显示状态
    input.focus(); // 将焦点返回到输入框
}


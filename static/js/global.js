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
// Show the input area when the + button is clicked
// 全局变量，用于跟踪当前活动的关闭函数
let activeCloseListener = null;

// 修正后的 showTagInput 函数
function showTagInput(imageId) {
    const inputArea = document.getElementById('tag-input-area-' + imageId);
    const addButton = document.getElementById('add-tag-btn-' + imageId);
    const newTagInput = document.getElementById('new-tag-input-' + imageId);

    // 如果之前有活动的监听器，先移除它
    if (activeCloseListener) {
        document.removeEventListener('click', activeCloseListener);
    }

    // 显示输入区域并聚焦
    inputArea.classList.remove('hidden');
    newTagInput.focus();

    // 隐藏"+"按钮
    addButton.classList.add('hidden');

    // 定义一个具名的关闭函数，以便我们之后可以移除它
    const handleClickOutside = (event) => {
        // 如果点击发生在输入区域或添加按钮之外
        if (!inputArea.contains(event.target) && !addButton.contains(event.target)) {
            inputArea.classList.add('hidden');
            addButton.classList.remove('hidden');
            // **【核心修复】** 移除监听器，避免内存泄漏和重复绑定
            document.removeEventListener('click', handleClickOutside);
            activeCloseListener = null; // 清空引用
        }
    };

    // 添加新的监听器
    document.addEventListener('click', handleClickOutside);
    // 保存对当前监听器的引用
    activeCloseListener = handleClickOutside;
}


// Submit the tag
function submitTag(imageId) {
    const newTagInput = document.getElementById('new-tag-input-' + imageId);
    const newTag = newTagInput.value.trim();

    // 验证标签
    const tagRegex = /^[a-zA-Z0-9\u4e00-\u9fa5\s]+$/;
    if (!newTag || !tagRegex.test(newTag)) {
        showToast('标签无效！请输入有效的标签。', 'warning');
        return;
    }

    var evId = 'add-tag-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
    // showToast('正在添加标签...', 'loading', { id: evId });
    fetch('/add_tag', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image_id: imageId, tag: newTag })
    })
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                showToast('标签已添加', 'success', { id: evId, replace: true });
                const container = document.getElementById('image-' + imageId + '-tags');
                if (container) {
                    // **【核心修复】**
                    // 1. 使用模板字符串定义新标签的HTML结构，确保结构始终正确
                    const newTagHTML = `
                    <div id="tag-${newTag}-${imageId}" class="flex items-center justify-center relative group/tag-content">
                        <span class="bg-white h-9 w-auto hover:bg-gray-200 cursor-pointer dark:bg-gray-600 dark:hover:bg-gray-500 smooth--trans text-black dark:text-white px-3 rounded-full text-base font-medium flex justify-center items-center relative"
                              onclick="addTag('${newTag}')">${newTag}</span>
                        <button class="absolute -top-2.5 -right-3 flex h-full items-center pr-1 pl-0.5 hidden group-hover/tag-content:block"
                                onclick="deleteTag(${imageId}, '${newTag}')">
                            <svg class="w-5 fill-gray-400 text-gray-600 hover:text-gray-600 hover:fill-gray-300 transition-colors duration-300"
                                 xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" d="m9.75 9.75 4.5 4.5m0-4.5-4.5 4.5M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z" />
                            </svg>
                        </button>
                    </div>`;

                    // 2. 创建一个临时div来将字符串转换为DOM元素
                    const tempDiv = document.createElement('div');
                    tempDiv.innerHTML = newTagHTML.trim();
                    const newTagElement = tempDiv.firstElementChild;

                    // 3. 在“添加”按钮（也就是最后一个元素）之前插入这个新创建的标签
                    container.insertBefore(newTagElement, container.lastElementChild);
                }
            } else {
                if (data.duplicate) {
                    showToast('标签已存在，请勿重复添加', 'warning', { id: evId, replace: true });
                } else {
                    showToast('标签添加失败，请稍后再试', 'error', { id: evId, replace: true });
                }
            }
        })
        .catch(error => {
            console.error('Error adding tag:', error);
            showToast('发生错误，请稍后再试', 'error', { id: evId, replace: true });
        });

    // 清理并隐藏输入区域
    newTagInput.value = '';
    const inputArea = document.getElementById('tag-input-area-' + imageId);
    const addButton = document.getElementById('add-tag-btn-' + imageId);
    inputArea.classList.add('hidden');
    addButton.classList.remove('hidden');
    addButton.classList.add('group-hover/tag-area:opacity-100');

    if (activeCloseListener) {
        document.removeEventListener('click', activeCloseListener);
        activeCloseListener = null;
    }
}

function deleteTag(imageID, tagName) {
    showConfirm("确定要删除标签'" + tagName + "'吗？", function (ok) {
        if (!ok) return;
        var evId = 'del-tag-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
        // showToast('正在删除标签...', 'loading', { id: evId });
        fetch('/remove_tag', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ image_id: imageID, tag: tagName })
        })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    showToast('标签已删除', 'success', { id: evId, replace: true });
                    var el = document.getElementById('tag-' + tagName + '-' + imageID);
                    if (el) el.remove();
                } else {
                    showToast('删除标签失败，请稍后再试', 'error', { id: evId, replace: true });
                }
            })
            .catch(function (error) {
                console.error('Error deleting tag:', error);
                showToast('发生错误，请稍后再试', 'error', { id: evId, replace: true });
            });
    });
}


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

function toggleLike(imageID) {
    const heartIcon = document.getElementById('heart-' + imageID);
    const heartButton = document.getElementById('like-btn-' + imageID);
    if (heartIcon.src.includes('heart.svg')) {
        heartIcon.src = '../static/imgs/heart-filled.svg';
        heartButton.classList.remove('opacity-0');
        heartIcon.classList.replace('hover:opacity-50', 'hover:opacity-80');
        // heartButton.classList.remove('group-hover:block');
    } else {
        heartIcon.src = '../static/imgs/heart.svg';
        heartButton.classList.add('opacity-0');
        heartButton.classList.add('group-hover:opacity-100');
        heartIcon.classList.replace('hover:opacity-80', 'hover:opacity-50');
    }
    // 同步 more menu 中的文字
    const likeText = document.getElementById('like-text-' + imageID);
    if (likeText) {
        likeText.textContent = heartIcon.src.includes('heart.svg') ? '喜欢' : '已喜欢';
    }

    fetch('/toggle_like', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify({
            image_id: imageID
        })
    })
        .then(response => response.json())
        .then(data => {
            console.log("Response from server:", data);
        })
        .catch(error => {
            console.error('Error toggling like:', error);
        });
}

function toggleMoreMenu(id, event) {
    event.stopPropagation();
    // Close any other open more menus (image and gallery)
    document.querySelectorAll('.more-menu').forEach(menu => {
        if (menu.id !== 'more-menu-' + id) {
            menu.classList.add('hidden');
        }
    });
    const menu = document.getElementById('more-menu-' + id);
    if (!menu) return;
    menu.classList.toggle('hidden');
    // Close when clicking outside
    if (!menu.classList.contains('hidden')) {
        setTimeout(() => {
            const handler = function (e) {
                if (!menu.contains(e.target) && e.target.id !== 'more-btn-' + id) {
                    menu.classList.add('hidden');
                    document.removeEventListener('click', handler);
                }
            };
            document.addEventListener('click', handler);
        }, 0);
    }
}

function deleteImage(imageId) {
    showConfirm('确定要删除该图片吗？此操作不可撤销。', function (ok) {
        if (!ok) return;
        var menu = document.getElementById('more-menu-' + imageId);
        if (menu) menu.classList.add('hidden');
        var evId = 'del-img-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
        // showToast('正在删除图片...', 'loading', { id: evId });

        fetch('/delete_image', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ image_id: imageId })
        })
            .then(function (response) { return response.json(); })
            .then(function (data) {
                if (data.success) {
                    showToast('图片已删除', 'success', { id: evId, replace: true });
                    setTimeout(function () { location.reload(); }, 800);
                } else {
                    showToast(data.message || '删除图片失败', 'error', { id: evId, replace: true });
                }
            })
            .catch(function (error) {
                console.error('Error deleting image:', error);
                showToast('发生错误，请稍后再试', 'error', { id: evId, replace: true });
            });
    });
}

function toggleGalleryMenu(galleryName, event) {
    event.stopPropagation();
    // Close any other open menus
    document.querySelectorAll('.more-menu').forEach(menu => {
        if (menu.id !== 'gallery-menu-' + galleryName) {
            menu.classList.add('hidden');
        }
    });
    const menu = document.getElementById('gallery-menu-' + galleryName);
    if (!menu) return;
    menu.classList.toggle('hidden');
    if (!menu.classList.contains('hidden')) {
        setTimeout(() => {
            const handler = function (e) {
                if (!menu.contains(e.target)) {
                    menu.classList.add('hidden');
                    document.removeEventListener('click', handler);
                }
            };
            document.addEventListener('click', handler);
        }, 0);
    }
}

function renameGallery(oldName) {
    showPrompt('修改相册名称', { defaultValue: oldName, placeholder: '输入新的相册名称' }, function (newName) {
        if (!newName || newName.trim() === '' || newName.trim() === oldName) return;
        var evId = 'rename-gal-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
        // showToast('正在重命名相册...', 'loading', { id: evId });
        fetch('/rename_gallery', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ old_name: oldName, new_name: newName.trim() })
        })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (d.success) {
                    showToast('相册已重命名', 'success', { id: evId, replace: true });
                    setTimeout(function () { location.reload(); }, 800);
                }
                else { showToast(d.message || '重命名失败', 'error', { id: evId, replace: true }); }
            })
            .catch(function (e) { console.error(e); showToast('发生错误', 'error', { id: evId, replace: true }); });
    });
}

function deleteGallery(galleryName) {
    showConfirm('确定要删除相册 "' + galleryName + '" 吗？图片不会被删除，将移至未归类。', function (ok) {
        if (!ok) return;
        var evId = 'del-gal-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
        // showToast('正在删除相册...', 'loading', { id: evId });
        fetch('/delete_gallery', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ gallery_name: galleryName })
        })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (d.success) {
                    showToast('相册已删除', 'success', { id: evId, replace: true, duration: 1500 });
                    var card = document.querySelector('[data-gallery-name="' + galleryName.replace(/"/g, '&quot;') + '"]');
                    if (card) {
                        card.style.transition = 'opacity 0.3s ease, transform 0.3s ease';
                        card.style.opacity = '0';
                        card.style.transform = 'scale(0.95)';
                        setTimeout(function () {
                            card.remove();
                            // Refill from next page if available
                            if (typeof PAGE_STATE !== 'undefined' && PAGE_STATE.currentPage < PAGE_STATE.totalPages) {
                                var remaining = document.querySelectorAll('[data-gallery-name]');
                                if (remaining.length < 12) {
                                    var nextPage = PAGE_STATE.currentPage + 1;
                                    fetch('/api/galleries?page=' + nextPage + '&sort=' + PAGE_STATE.sortBy + '&order=' + PAGE_STATE.order)
                                        .then(function (r) { return r.json(); })
                                        .then(function (data) {
                                            if (data.galleries && data.galleries.length > 0) {
                                                appendGalleryCard(data.galleries[0]);
                                                PAGE_STATE.totalPages = data.total_pages;
                                            }
                                        });
                                }
                            }
                        }, 300);
                    }
                }
                else { showToast(d.message || '删除失败', 'error', { id: evId, replace: true }); }
            })
            .catch(function (e) { console.error(e); showToast('发生错误', 'error', { id: evId, replace: true }); });
    });
}

function appendGalleryCard(gallery) {
    var grid = document.querySelector('.flex.flex-wrap.-mx-4');
    if (!grid) return;
    var coverUrl = '/gallery_cover/' + encodeURIComponent(gallery.name) + '/';
    var galleryUrl = '/gallery-' + encodeURIComponent(gallery.name) + '/';
    // Build gallery more menu
    var menuHtml = '<div id="gallery-menu-' + gallery.name + '" class="more-menu hidden absolute right-0 top-full mt-2 w-40 bg-white dark:bg-gray-700 rounded-xl shadow-lg border border-gray-200 dark:border-gray-600 py-1 z-50">' +
        '<button onclick="event.stopPropagation(); renameGallery(\'' + gallery.name + '\')" class="w-full text-left px-4 py-2 text-sm text-gray-700 dark:text-gray-200 hover:bg-gray-100 dark:hover:bg-gray-600 smooth--trans">修改名称</button>' +
        '<button onclick="event.stopPropagation(); deleteGallery(\'' + gallery.name + '\')" class="w-full text-left px-4 py-2 text-sm text-red-500 hover:bg-gray-100 dark:hover:bg-gray-600 smooth--trans">删除相册</button>' +
        '</div>';
    var coverContent = gallery.image_count === 0
        ? '<div class="w-full h-full flex items-center justify-center bg-gray-100 dark:bg-gray-700"><span class="text-lg font-semibold text-gray-400 dark:text-gray-500">空相册</span></div>'
        : '<img src="' + coverUrl + '" class="object-cover w-full h-full">';
    var html = '<div data-gallery-name="' + gallery.name + '" class="w-1/2 md:w-1/4 xl:w-1/6 px-4 mb-8 relative group smooth--trans" style="opacity:0;transform:scale(0.95);transition:opacity 0.3s ease,transform 0.3s ease">' +
        '<div class="aspect-square rounded-lg overflow-hidden shadow-lg dark:shadow-md dark:shadow-zinc-500 smooth--trans cursor-pointer relative group/cover">' +
        '<a href="' + galleryUrl + '" class="block w-full h-full group-hover/cover:opacity-75 smooth--trans">' + coverContent + '</a>' +
        '<div class="absolute bottom-3 right-3 z-10">' +
        '<button onclick="toggleGalleryMenu(\'' + gallery.name + '\', event)" class="group/more w-8 h-8 hover:w-[80px] rounded-full bg-black/40 hover:bg-black/60 opacity-0 group-hover/cover:opacity-100 flex items-center overflow-hidden transition-all duration-300 ease-in-out pl-6">' +
        '<span class="whitespace-nowrap text-white text-sm opacity-0 group-hover/more:opacity-100 transition-opacity duration-150">更多</span>' +
        '<img src="../static/imgs/more_vert.svg" class="absolute right-1.5 top-1/2 -translate-y-1/2 w-5 h-5 flex-shrink-0"></button>' + menuHtml + '</div>' +
        '</div>' +
        '<div class="mt-2 text-lg font-bold text-center w-auto"><a href="' + galleryUrl + '">' +
        '<span class="cursor-pointer smooth--trans text-gray-600 dark:text-gray-400 hover:underline hover:text-gray-500 dark:hover:text-gray-300">' + gallery.name + '</span></a></div></div>';
    var addBtn = grid.querySelector('.flex.justify-center.mt-4');
    var temp = document.createElement('div');
    temp.innerHTML = html;
    var newCard = temp.firstElementChild;
    if (addBtn) {
        grid.insertBefore(newCard, addBtn);
    } else {
        grid.appendChild(newCard);
    }
    // Animate in
    requestAnimationFrame(function () {
        newCard.style.opacity = '1';
        newCard.style.transform = 'scale(1)';
    });
}

function removeImageFromGallery(imageId, galleryName) {
    showConfirm('确定要从 "' + galleryName + '" 中移除此图片吗？', function (ok) {
        if (!ok) return;
        var menu = document.getElementById('more-menu-' + imageId);
        if (menu) menu.classList.add('hidden');
        var evId = 'rm-img-gal-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
        // showToast('正在移除图片...', 'loading', { id: evId });
        fetch('/remove_image_from_gallery', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ image_id: imageId, gallery_name: galleryName })
        })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (d.success) {
                    showToast('图片已移除', 'success', { id: evId, replace: true });
                    setTimeout(function () { location.reload(); }, 800);
                } else { showToast(d.message || '移除失败', 'error', { id: evId, replace: true }); }
            })
            .catch(function (e) { console.error(e); showToast('发生错误', 'error', { id: evId, replace: true }); });
    });
}

function showGalleryInput(imageId) {
    // Close image more menu
    var menu = document.getElementById('more-menu-' + imageId);
    if (menu) menu.classList.add('hidden');
    // Fetch gallery names for autocomplete, then show styled prompt
    fetch('/get_galleries')
        .then(function (r) { return r.json(); })
        .then(function (d) {
            var existingNames = d.galleries || [];
            showPrompt('添加到相册', {
                placeholder: '输入相册名称',
                suggestions: existingNames,
                showCreateIfNew: true,
                createLabel: '创建并添加该图片到相册'
            }, function (galleryName) {
                if (!galleryName || !galleryName.trim()) return;
                var name = galleryName.trim();
                var isNew = existingNames.indexOf(name) === -1;
                submitAddToGallery(imageId, name, isNew);
            });
        });
}

function submitAddToGallery(imageId, galleryName, isNew) {
    var evId = 'add-to-gal-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
    var loadingMsg = isNew ? '正在创建相册并添加图片...' : '正在添加到相册...';
    showToast(loadingMsg, 'loading', { id: evId });
    fetch('/add_image_to_gallery', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image_id: imageId, gallery_name: galleryName })
    })
        .then(function (r) { return r.json(); })
        .then(function (d) {
            if (d.success) {
                var successMsg = isNew ? '已创建相册并添加图片' : '已添加到相册';
                showToast(successMsg, 'success', { id: evId, replace: true });
            } else if (d.duplicate) {
                showToast('图片已在该相册中', 'info', { id: evId, replace: true });
            } else {
                showToast(d.message || '添加失败', 'error', { id: evId, replace: true });
            }
        })
        .catch(function (e) {
            console.error('Error adding to gallery:', e);
            showToast('发生错误', 'error', { id: evId, replace: true });
        });
}

function setGalleryCover(imageId, galleryName) {
    const menu = document.getElementById('more-menu-' + imageId);
    if (menu) menu.classList.add('hidden');
    var evId = 'set-cover-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
    // showToast('正在设置封面...', 'loading', { id: evId });
    fetch('/set_gallery_cover', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image_id: imageId, gallery_name: galleryName })
    })
        .then(response => response.json())
        .then(data => {
            if (data.success) {
                showToast('封面已更新', 'success', { id: evId, replace: true });
            } else {
                showToast(data.message || '设置封面失败', 'error', { id: evId, replace: true });
            }
        })
        .catch(error => {
            console.error('Error setting cover:', error);
            showToast('发生错误，请稍后再试', 'error', { id: evId, replace: true });
        });
}

function createGallery() {
    showPrompt('创建新相册', { placeholder: '输入新相册名称' }, function (name) {
        if (!name || name.trim() === '') return;
        var evId = 'create-gal-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
        // showToast('正在创建相册...', 'loading', { id: evId });
        fetch('/create_gallery', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: name.trim() })
        })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (d.success) {
                    showToast('相册已创建', 'success', { id: evId, replace: true });
                    setTimeout(function () { location.href = '/gallery-' + encodeURIComponent(name.trim()) + '/'; }, 800);
                }
                else { showToast(d.message || '创建失败', 'error', { id: evId, replace: true }); }
            })
            .catch(function (e) { console.error(e); showToast('发生错误', 'error', { id: evId, replace: true }); });
    });
}

// ── Multi-select state machine ───────────────────────────────────
var MultiSelect = (function () {
    var STORAGE_KEY = 'multiselect-ids';
    var state = { active: false, selected: new Set() };
    var toolbar = null;

    function saveToStorage() {
        var ids = Array.from(state.selected);
        if (ids.length > 0) {
            sessionStorage.setItem(STORAGE_KEY, JSON.stringify(ids));
        } else {
            sessionStorage.removeItem(STORAGE_KEY);
        }
    }

    function loadFromStorage() {
        try {
            var raw = sessionStorage.getItem(STORAGE_KEY);
            return raw ? JSON.parse(raw) : [];
        } catch (e) { return []; }
    }

    function getToolbar() {
        if (toolbar) return toolbar;
        toolbar = document.getElementById('selection-toolbar');
        return toolbar;
    }

    function updateToolbar() {
        var tb = getToolbar();
        if (!tb) return;
        var count = state.selected.size;
        var imageGrid = document.getElementById('image_grid');
        var galleryName = imageGrid ? (imageGrid.dataset.galleryName || '') : '';
        var isInGallery = galleryName !== '' && galleryName !== '所有图片' && galleryName !== '未归类' && galleryName !== '上传图片';

        if (!state.active || count === 0) {
            tb.classList.remove('selection-toolbar-enter');
            tb.classList.add('selection-toolbar-exit');
            clearTimeout(tb._exitTimer);
            tb._exitTimer = setTimeout(function () { tb.innerHTML = ''; }, 250);
            return;
        }

        var html = '';
        html += '<span class="text-gray-800 dark:text-gray-200 font-semibold text-sm whitespace-nowrap">已选择 <span id="selected-count">' + count + '</span> 张</span>';
        html += '<button onclick="MultiSelect.batchAddToGallery()" class="flex items-center gap-1 px-3 py-1.5 rounded-full bg-gray-100 hover:bg-gray-200 dark:bg-gray-700 dark:hover:bg-gray-600 text-gray-700 dark:text-gray-300 text-xs font-semibold smooth--trans whitespace-nowrap">';
        html += '<svg class="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" d="M12 10.5v6m3-3H9m4.06-7.19l-2.12-2.12a1.5 1.5 0 00-1.061-.44H4.5A2.25 2.25 0 002.25 6v12A2.25 2.25 0 004.5 20.25h15A2.25 2.25 0 0021.75 18V9a2.25 2.25 0 00-2.25-2.25h-5.379a1.5 1.5 0 01-1.06-.44z"/></svg>';
        html += '添加到相册</button>';
        if (isInGallery) {
            html += '<button onclick="MultiSelect.batchRemoveFromGallery(\'' + galleryName.replace(/'/g, "\\'") + '\')" class="flex items-center gap-1 px-3 py-1.5 rounded-full bg-gray-100 hover:bg-gray-200 dark:bg-gray-700 dark:hover:bg-gray-600 text-gray-700 dark:text-gray-300 text-xs font-semibold smooth--trans whitespace-nowrap">';
            html += '<svg class="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" d="M22 10.5h-6m-2.25-4.125a3.375 3.375 0 11-6.75 0 3.375 3.375 0 016.75 0zM4 19.235v-.11a6.375 6.375 0 0112.75 0v.109A12.318 12.318 0 0110.374 21c-2.331 0-4.512-.645-6.374-1.766z"/></svg>';
            html += '从相册移除</button>';
        }
        html += '<button onclick="MultiSelect.batchDelete()" class="flex items-center gap-1 px-3 py-1.5 rounded-full bg-red-50 hover:bg-red-100 dark:bg-red-900/30 dark:hover:bg-red-900/50 text-red-600 dark:text-red-400 text-xs font-semibold smooth--trans whitespace-nowrap">';
        html += '<svg class="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" d="M14.74 9l-.346 9m-4.788 0L9.26 9m9.968-3.21c.342.052.682.107 1.022.166m-1.022-.165L18.16 19.673a2.25 2.25 0 01-2.244 2.077H8.084a2.25 2.25 0 01-2.244-2.077L4.772 5.79m14.456 0a48.108 48.108 0 00-3.478-.397m-12 .562c.34-.059.68-.114 1.022-.165m0 0a48.11 48.11 0 013.478-.397m7.5 0v-.916c0-1.18-.91-2.164-2.09-2.201a51.964 51.964 0 00-3.32 0c-1.18.037-2.09 1.022-2.09 2.201v.916m7.5 0a48.667 48.667 0 00-7.5 0"/></svg>';
        html += '删除</button>';
        html += '<button onclick="MultiSelect.exit()" class="ml-1 p-1.5 rounded-full hover:bg-gray-200 dark:hover:bg-gray-700 text-gray-400 dark:text-gray-500 smooth--trans">';
        html += '<svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/></svg>';
        html += '</button>';

        clearTimeout(tb._exitTimer);
        tb.innerHTML = html;
        tb.classList.remove('selection-toolbar-exit');
        tb.classList.add('selection-toolbar-enter');
    }

    function updateCardUI(imageId) {
        var card = document.getElementById('image-' + imageId);
        if (!card) return;
        if (state.selected.has(imageId)) {
            card.classList.add('image-card-selected');
        } else {
            card.classList.remove('image-card-selected');
        }
        var cb = document.getElementById('select-' + imageId);
        if (cb) cb.checked = state.selected.has(imageId);
    }

    function getSelectedIds() {
        return Array.from(state.selected);
    }

    function doBatchFetch(url, body, opts, onSuccess) {
        var evId = opts.id || ('batch-' + Date.now());
        // showToast(opts.loadingMsg || '正在处理...', 'loading', { id: evId });
        fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (d.success) {
                    showToast(d.message || '操作成功', 'success', { id: evId, replace: true });
                    if (onSuccess) onSuccess(d);
                } else {
                    showToast(d.message || '操作失败', 'error', { id: evId, replace: true });
                }
            })
            .catch(function () { showToast('发生错误，请稍后再试', 'error', { id: evId, replace: true }); });
    }

    // Restore selection from sessionStorage for current page's images
    function restoreSelection() {
        var saved = loadFromStorage();
        if (saved.length === 0) return;
        saved.forEach(function (id) {
            state.selected.add(id);
            updateCardUI(id);
        });
        if (state.selected.size > 0) {
            updateToolbar();
        }
    }

    return {
        isActive: function () { return state.active; },

        enter: function () {
            state.active = true;
            state.selected.clear();
            document.body.classList.add('multi-select-active');
            restoreSelection();
        },

        exit: function () {
            sessionStorage.removeItem(STORAGE_KEY);
            document.querySelectorAll('.multi-select-checkbox input[type="checkbox"]').forEach(function (cb) { cb.checked = false; });
            document.querySelectorAll('.image-card-selected').forEach(function (card) { card.classList.remove('image-card-selected'); });
            state.active = false;
            state.selected.clear();
            document.body.classList.remove('multi-select-active');
            updateToolbar();
        },

        toggle: function (imageId) {
            if (!state.active) return;
            if (state.selected.has(imageId)) {
                state.selected.delete(imageId);
            } else {
                state.selected.add(imageId);
            }
            updateCardUI(imageId);
            updateToolbar();
            saveToStorage();
        },

        getSelectedIds: getSelectedIds,

        batchLike: function () {
            var ids = getSelectedIds();
            if (ids.length === 0) { showToast('请先选择图片', 'warning'); return; }
            doBatchFetch('/batch_toggle_like', { image_ids: ids },
                { loadingMsg: '正在批量喜欢...' },
                function () {
                    sessionStorage.removeItem(STORAGE_KEY);
                    MultiSelect.exit();
                    setTimeout(function () { location.reload(); }, 600);
                });
        },

        batchAddToGallery: function () {
            var ids = getSelectedIds();
            if (ids.length === 0) { showToast('请先选择图片', 'warning'); return; }
            fetch('/get_galleries')
                .then(function (r) { return r.json(); })
                .then(function (d) {
                    var names = d.galleries || [];
                    showPrompt('添加到相册', {
                        placeholder: '输入相册名称',
                        suggestions: names,
                        showCreateIfNew: true,
                        createLabel: '创建并添加所选图片到相册'
                    }, function (galleryName) {
                        if (!galleryName || !galleryName.trim()) return;
                        var name = galleryName.trim();
                        var bEvId = 'batch-add-' + Date.now() + '-' + Math.random().toString(36).slice(2,8);
                        showToast('正在批量添加...', 'loading', { id: bEvId });
                        doBatchFetch('/batch_add_to_gallery', { image_ids: ids, gallery_name: name },
                            { id: bEvId, loadingMsg: '正在批量添加...' },
                            function () { MultiSelect.exit(); });
                    });
                });
        },

        batchRemoveFromGallery: function (galleryName) {
            var ids = getSelectedIds();
            if (ids.length === 0) { showToast('请先选择图片', 'warning'); return; }
            showConfirm('确定要从 "' + galleryName + '" 中移除 ' + ids.length + ' 张图片吗？', function (ok) {
                if (!ok) return;
                doBatchFetch('/batch_remove_from_gallery', { image_ids: ids, gallery_name: galleryName },
                    { loadingMsg: '正在批量移除...' },
                    function () {
                        sessionStorage.removeItem(STORAGE_KEY);
                        MultiSelect.exit();
                        setTimeout(function () { location.reload(); }, 800);
                    });
            });
        },

        batchDelete: function () {
            var ids = getSelectedIds();
            if (ids.length === 0) { showToast('请先选择图片', 'warning'); return; }
            showConfirm('确定要删除 ' + ids.length + ' 张图片吗？此操作不可撤销。', function (ok) {
                if (!ok) return;
                doBatchFetch('/batch_delete_image', { image_ids: ids },
                    { loadingMsg: '正在批量删除...' },
                    function () {
                        sessionStorage.removeItem(STORAGE_KEY);
                        MultiSelect.exit();
                        setTimeout(function () { location.reload(); }, 800);
                    });
            });
        }
    };
})();

// ── Global multi-select toggle ────────────────────────────────────
function toggleMultiSelectMode() {
    if (MultiSelect.isActive()) {
        MultiSelect.exit();
    } else {
        MultiSelect.enter();
    }
}

function toggleImageSelection(imageId) {
    MultiSelect.toggle(imageId);
}

// ── Delegated click handler for card selection ────────────────────
document.addEventListener('click', function (e) {
    if (!MultiSelect.isActive()) return;
    if (e.target.closest('button') || e.target.closest('input') || e.target.closest('a') ||
        e.target.closest('.more-menu') || e.target.closest('#prompt-overlay')) return;
    var el = e.target;
    while (el) {
        if (el.id) {
            var match = el.id.match(/^image-(\d+)$/);
            if (match) {
                MultiSelect.toggle(parseInt(match[1], 10));
                return;
            }
        }
        el = el.parentElement;
    }
});

// ── Auto-restore multi-select on page load ────────────────────────
(function () {
    try {
        var raw = sessionStorage.getItem('multiselect-ids');
        if (raw) {
            var ids = JSON.parse(raw);
            if (ids.length > 0) {
                MultiSelect.enter();
            }
        }
    } catch (e) {}
})();
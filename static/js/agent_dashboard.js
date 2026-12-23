let activeSearchKeyword = '';
/* ==============================================================================
   AI AGENT ORCHESTRATOR DASHBOARD — CLIENT SCRIPT (PHASE 9)
   ============================================================================== */

let currentTab = 'overview';
let currentJobPage = 1;
let currentSyncPage = 1;
let currentAuditPage = 1;
let selectedFile = null;
let currentPendingJobData = null;
let jobFilterTimeout = null;
let cachedConnectors = [];

// ==============================================================================
// URL HELPER FUNCTIONS — Đảm bảo định dạng chuẩn xác và ngăn chặn lỗi 404 URL
// ==============================================================================
function getJobDetailUrl(jobId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getJobDetailUrl) {
        return window.AGENT_CONFIG.endpoints.getJobDetailUrl(jobId);
    }
    return `/api/v1/agent/ingestion/jobs/${jobId}`;
}

function getMapPreviewUrl(jobId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getMapPreviewUrl) {
        return window.AGENT_CONFIG.endpoints.getMapPreviewUrl(jobId);
    }
    return `/api/v1/agent/ingestion/jobs/${jobId}/map-preview`;
}

function getValidateUrl(jobId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getValidateUrl) {
        return window.AGENT_CONFIG.endpoints.getValidateUrl(jobId);
    }
    return `/api/v1/agent/ingestion/jobs/${jobId}/validate`;
}

function getExecuteUrl(jobId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getExecuteUrl) {
        return window.AGENT_CONFIG.endpoints.getExecuteUrl(jobId);
    }
    return `/api/v1/agent/ingestion/jobs/${jobId}/execute`;
}

function getSyncJobUrl(jobId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getSyncJobUrl) {
        return window.AGENT_CONFIG.endpoints.getSyncJobUrl(jobId);
    }
    return `/api/v1/agent/jobs/${jobId}/sync`;
}

function getSocialAutoAnalyzeUrl(jobId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getSocialAutoAnalyzeUrl) {
        return window.AGENT_CONFIG.endpoints.getSocialAutoAnalyzeUrl(jobId);
    }
    return `/api/v1/agent/ingestion/jobs/${jobId}/social-auto-analyze`;
}

function getConnectorDetailUrl(connectorId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getConnectorDetailUrl) {
        return window.AGENT_CONFIG.endpoints.getConnectorDetailUrl(connectorId);
    }
    return `/api/v1/agent/connectors/${connectorId}`;
}

function getToggleConnectorUrl(connectorId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getToggleConnectorUrl) {
        return window.AGENT_CONFIG.endpoints.getToggleConnectorUrl(connectorId);
    }
    return `/api/v1/agent/connectors/${connectorId}/toggle`;
}

function getTestConnectorUrl(connectorId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getTestConnectorUrl) {
        return window.AGENT_CONFIG.endpoints.getTestConnectorUrl(connectorId);
    }
    return `/api/v1/agent/connectors/${connectorId}/test`;
}

function getSyncLogDetailUrl(syncId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getSyncLogDetailUrl) {
        return window.AGENT_CONFIG.endpoints.getSyncLogDetailUrl(syncId);
    }
    return `/api/v1/agent/sync-logs/${syncId}`;
}

function getRetrySyncUrl(syncId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getRetrySyncUrl) {
        return window.AGENT_CONFIG.endpoints.getRetrySyncUrl(syncId);
    }
    return `/api/v1/agent/sync-logs/${syncId}/retry`;
}

function getApprovalDetailUrl(approvalId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getApprovalDetailUrl) {
        return window.AGENT_CONFIG.endpoints.getApprovalDetailUrl(approvalId);
    }
    return `/api/v1/agent/approvals/${approvalId}`;
}

function getApproveUrl(approvalId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getApproveUrl) {
        return window.AGENT_CONFIG.endpoints.getApproveUrl(approvalId);
    }
    return `/api/v1/agent/approvals/${approvalId}/approve`;
}

function getRejectUrl(approvalId) {
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.getRejectUrl) {
        return window.AGENT_CONFIG.endpoints.getRejectUrl(approvalId);
    }
    return `/api/v1/agent/approvals/${approvalId}/reject`;
}

// Khởi tạo giao diện khi nạp xong DOM
document.addEventListener('DOMContentLoaded', () => {
    initDragAndDrop();
    loadDashboardStats();
    populateApprovalDatasetsDropdown();

    // Kiểm tra deep link tới một Job cụ thể
    if (window.AGENT_CONFIG && window.AGENT_CONFIG.targetJobId) {
        switchTab('jobs');
        openJobDetail(window.AGENT_CONFIG.targetJobId);
    }
});

/* --------------------------------------------------------------------------
   CHUYỂN ĐỔI TAB (TAB SWITCHER)
   -------------------------------------------------------------------------- */
function switchTab(tabId) {
    currentTab = tabId;

    document.querySelectorAll('.agent-tab-item').forEach(el => {
        el.classList.toggle('active', el.getAttribute('data-tab') === tabId);
    });

    document.querySelectorAll('.agent-pane').forEach(el => {
        el.classList.toggle('active', el.id === `pane-${tabId}`);
    });

    const tabTitles = {
        'overview': 'Bảng điều khiển Tổng quan',
        'ingestion': 'Tiếp nhận & Phân loại Dữ liệu',
        'decision-support': 'Quyết định & Giải pháp (Phát lệnh Điều phối)',
        'jobs': 'Phiên xử lý dữ liệu (Quản lý Job)',
        'approvals': 'Kiểm duyệt Lệnh điều phối (Human-in-the-Loop)',
        'tasks': 'Không Gian Xử Lý Tác Vụ Phòng Ban (Closed-Loop Resolution)',
        'audit-logs': 'Nhật ký kiểm toán Hệ thống'
    };
    const bcEl = document.getElementById('currentBreadcrumbTitle');
    if (bcEl && tabTitles[tabId]) {
        bcEl.innerText = tabTitles[tabId];
    }

    if (tabId === 'overview') {
        loadDashboardStats();
    } else if (tabId === 'decision-support') {
        loadDecisionSupportTab(true);
    } else if (tabId === 'jobs') {
        loadJobs(currentJobPage);
    } else if (tabId === 'connectors') {
        loadConnectors();
    } else if (tabId === 'sync-logs') {
        loadSyncLogs(currentSyncPage);
    } else if (tabId === 'tasks') {
        loadTasks(currentTaskPage || 1);
    } else if (tabId === 'approvals') {
        const preselect = pendingApprovalDatasetPreselect;
        pendingApprovalDatasetPreselect = null;
        if (preselect !== null && preselect !== undefined) {
            // Cập nhật badge & load approvals song song không chờ fetch datasets nếu đã có cache
            const sel = document.getElementById('approvalDatasetSelector');
            if (sel && Array.from(sel.options).some(o => o.value === String(preselect))) {
                sel.value = String(preselect);
                updateApprovalDatasetMetaBadge(preselect);
            }
            populateApprovalDatasetsDropdown(preselect).then(() => {
                updateApprovalDatasetMetaBadge(preselect);
            });
            loadApprovals(1, { silent: hasRenderedApprovalsOnce, overrideDatasetId: preselect });
        } else {
            populateApprovalDatasetsDropdown(null);
            loadApprovals(1, { silent: hasRenderedApprovalsOnce });
        }
    } else if (tabId === 'audit-logs') {
        loadAuditLogs(currentAuditPage);
    }
}

/* --------------------------------------------------------------------------
   TAB 1: THỐNG KÊ TỔNG QUAN (DASHBOARD STATS)
   -------------------------------------------------------------------------- */
async function loadDashboardStats() {
    try {
        const res = await fetch(window.AGENT_CONFIG.endpoints.stats);
        if (!res.ok) {
            if (res.status === 401) {
                window.location.href = '/';
                return;
            }
            throw new Error(`HTTP ${res.status}`);
        }
        const data = await res.json();
        if (data.status === 'success' && data.data) {
            renderDashboardStats(data.data);
        }
    } catch (err) {
        console.error('Lỗi khi nạp dữ liệu thống kê tổng quan:', err);
        showToast('Không thể kết nối đến máy chủ để lấy số liệu tổng quan.', 'danger');
    }
}

function renderDashboardStats(stats) {
    // 1. Cập nhật các thẻ KPI
    document.getElementById('kpiTotalJobs').innerText = stats.total_jobs || 0;
    document.getElementById('kpiNeedingAction').innerText = stats.jobs_needing_action || 0;
    document.getElementById('kpiPendingApprovals').innerText = stats.pending_approvals || 0;

    const syncStats = stats.sync_stats || {};
    document.getElementById('kpiSyncSucceeded').innerText = syncStats.succeeded || 0;
    document.getElementById('kpiSyncFailedOrUnknown').innerText = (syncStats.failed || 0) + (syncStats.unknown_outcome || 0);

    // Cập nhật badges trên thanh điều hướng
    document.getElementById('tabJobsCountBadge').innerText = stats.total_jobs || 0;
    const apprBadge = document.getElementById('tabApprovalsCountBadge');
    if (apprBadge) apprBadge.innerText = stats.pending_approvals || 0;
    const taskBadge = document.getElementById('tabTasksCountBadge');
    if (taskBadge) {
        fetch('/api/v1/agent/tasks?limit=1').then(r => r.json()).then(res => {
            if (res.status === 'success' && res.data) {
                taskBadge.innerText = res.data.total || 0;
            }
        }).catch(() => {});
    }

    const syncAlert = document.getElementById('tabSyncAlertBadge');
    if (syncAlert) {
        if ((syncStats.failed || 0) + (syncStats.unknown_outcome || 0) > 0) {
            syncAlert.style.display = 'inline-block';
        } else {
            syncAlert.style.display = 'none';
        }
    }

    // 2. Render Cảnh báo / Alerts
    const alertsContainer = document.getElementById('overviewAlertsContainer');
    alertsContainer.innerHTML = '';
    if (stats.alerts && stats.alerts.length > 0) {
        stats.alerts.forEach(al => {
            const alertDiv = document.createElement('div');
            alertDiv.className = `alert-card alert-${al.level || 'warning'}`;
            alertDiv.innerHTML = `
                <i class="fas fa-triangle-exclamation alert-icon"></i>
                <div class="alert-content">
                    <div class="alert-title">${escapeHtml(al.title)}</div>
                    <div class="alert-desc">${escapeHtml(al.message)}</div>
                </div>
            `;
            alertsContainer.appendChild(alertDiv);
        });
    }

    // 3. Render 5 Job gần nhất
    const rjBody = document.getElementById('overviewRecentJobsBody');
    rjBody.innerHTML = '';
    if (!stats.recent_jobs || stats.recent_jobs.length === 0) {
        rjBody.innerHTML = '<tr><td colspan="7" style="text-align:center;padding:24px;color:var(--agent-text-muted);">Chưa có phiên xử lý nào trong hệ thống.</td></tr>';
    } else {
        stats.recent_jobs.forEach(j => {
            const tr = document.createElement('tr');
            tr.innerHTML = `
                <td><strong>#${j.job_id}</strong></td>
                <td><span style="font-weight:600;max-width:180px;display:inline-block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(j.file_name)}</span></td>
                <td><span class="status-badge badge-classified">${escapeHtml(j.detected_data_type || 'Chưa định loại')}</span></td>
                <td>${escapeHtml(j.department_name || '--')}</td>
                <td>${formatStatusBadge(j.status)}</td>
                <td style="font-size:0.78rem;color:var(--agent-text-muted);">${j.created_at || '--'}</td>
                <td>
                    <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="openJobDetail(${j.job_id})">
                        Chi tiết
                    </button>
                </td>
            `;
            rjBody.appendChild(tr);
        });
    }

    // 4. Render 5 lượt đồng bộ gần nhất (nếu có panel)
    const rsBody = document.getElementById('overviewRecentSyncsBody');
    if (rsBody) {
        rsBody.innerHTML = '';
        if (!stats.recent_syncs || stats.recent_syncs.length === 0) {
            rsBody.innerHTML = '<tr><td colspan="4" style="text-align:center;padding:20px;color:var(--agent-text-muted);">Chưa có phiên đồng bộ ngoại vi nào.</td></tr>';
        } else {
            stats.recent_syncs.forEach(s => {
                const tr = document.createElement('tr');
                tr.innerHTML = `
                    <td><strong>#${s.sync_id}</strong> (Job #${s.job_id})</td>
                    <td>${escapeHtml(s.connector_name || s.connector_type || 'Connector')}</td>
                    <td>${formatSyncStatusBadge(s.status)}</td>
                    <td style="font-size:0.75rem;color:var(--agent-text-muted);">${s.synced_at || '--'}</td>
                `;
                rsBody.appendChild(tr);
            });
        }
    }

    // 5. Render 5 phê duyệt gần nhất
    const raBody = document.getElementById('overviewRecentApprovalsBody');
    if (raBody) {
        raBody.innerHTML = '';
        if (!stats.recent_approvals || stats.recent_approvals.length === 0) {
            raBody.innerHTML = '<tr><td colspan="4" style="text-align:center;padding:20px;color:var(--agent-text-muted);">Không có yêu cầu phê duyệt nào.</td></tr>';
        } else {
            stats.recent_approvals.forEach(a => {
                const tr = document.createElement('tr');
                tr.innerHTML = `
                    <td><strong>#${a.approval_id}</strong></td>
                    <td>${escapeHtml(a.request_type || a.action_type || '--')}</td>
                    <td>${escapeHtml(a.department_name || '--')}</td>
                    <td>${formatApprovalStatusBadge(a.status)}</td>
                `;
                raBody.appendChild(tr);
            });
        }
    }
}

/* --------------------------------------------------------------------------
   TAB 2: TIẾP NHẬN & PHÂN LOẠI DỮ LIỆU (INGESTION & CLASSIFICATION)
   -------------------------------------------------------------------------- */
function initDragAndDrop() {
    const dropzone = document.getElementById('uploadDropzone');
    if (!dropzone) return;

    ['dragenter', 'dragover'].forEach(eventName => {
        dropzone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dropzone.classList.add('dragover');
        }, false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropzone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dropzone.classList.remove('dragover');
        }, false);
    });

    dropzone.addEventListener('drop', (e) => {
        const dt = e.dataTransfer;
        const files = dt.files;
        if (files && files.length > 0) {
            handleSingleFile(files[0]);
        }
    });
}

function handleFileSelected(e) {
    if (e.target.files && e.target.files.length > 0) {
        handleSingleFile(e.target.files[0]);
    }
}

function handleSingleFile(file) {
    const validExts = ['.csv', '.xlsx', '.xls', '.json'];
    const ext = file.name.substring(file.name.lastIndexOf('.')).toLowerCase();
    if (!validExts.includes(ext)) {
        showToast(`Định dạng tệp '${ext}' không được hỗ trợ. Vui lòng chọn .csv, .xlsx, .xls hoặc .json.`, 'danger');
        return;
    }

    selectedFile = file;
    document.getElementById('selectedFileName').innerText = file.name;
    document.getElementById('selectedFileSize').innerText = formatBytes(file.size);
    document.getElementById('selectedFileInfoBar').style.display = 'flex';
    document.getElementById('classificationResultCard').style.display = 'none';
}

function resetUploadForm() {
    selectedFile = null;
    document.getElementById('ingestFileInput').value = '';
    document.getElementById('selectedFileInfoBar').style.display = 'none';
    document.getElementById('classificationResultCard').style.display = 'none';
    document.getElementById('classifyLoadingBox').style.display = 'none';
}

async function uploadAndClassifyFile() {
    if (!selectedFile) {
        showToast('Vui lòng chọn một tệp tin hợp lệ trước.', 'warning');
        return;
    }

    // Kiểm tra tùy chọn Visual File RPA
    const visualChk = document.getElementById('chkVisualFileRpa');
    if (visualChk && visualChk.checked) {
        await streamVisualFileRpa(selectedFile);
        return;
    }

    const btn = document.getElementById('btnStartClassify');
    const loadingBox = document.getElementById('classifyLoadingBox');
    const progressText = document.getElementById('classifyProgressText');
    const resultCard = document.getElementById('classificationResultCard');

    btn.disabled = true;
    loadingBox.style.display = 'block';
    resultCard.style.display = 'none';
    progressText.innerText = 'Đang tải tệp tin và trích xuất cấu trúc bảng biểu...';

    const formData = new FormData();
    formData.append('file', selectedFile);

    try {
        const res = await fetch(window.AGENT_CONFIG.endpoints.classify, {
            method: 'POST',
            body: formData
        });

        const data = await res.json();
        loadingBox.style.display = 'none';
        btn.disabled = false;

        if (!res.ok || data.status !== 'success') {
            showToast(data.message || 'Lỗi khi nhận diện tệp dữ liệu.', 'danger');
            return;
        }

        // Hiển thị kết quả nhận diện
        currentPendingJobData = data.data;
        renderClassificationResult(data.data, data.job_status);
        if (typeof bindActiveFileToChat === 'function') {
            bindActiveFileToChat({ jobId: data.job_id, fileName: (data.data && data.data.file_name) || null });
        }
        showToast(`Tệp tin đã được phân loại thành công! (Mã Job #${data.job_id})`, 'success');

        // Refresh stats & cache
        invalidateSocialDatasetsCache();
        loadDashboardStats();

    } catch (err) {
        loadingBox.style.display = 'none';
        btn.disabled = false;
        console.error('Lỗi phân loại:', err);
        showToast('Lỗi mạng hoặc máy chủ không phản hồi trong quá trình tải tệp.', 'danger');
    }
}

function renderClassificationResult(data, jobStatus) {
    const card = document.getElementById('classificationResultCard');
    card.style.display = 'block';

    document.getElementById('clfStatusBadge').innerHTML = formatStatusBadge(jobStatus);
    document.getElementById('resDetectedType').innerText = data.detected_data_type || 'Chưa định loại';

    // Confidence Badge
    const confScore = Math.round((data.confidence_score || 0) * 100);
    const confLevel = data.confidence_level || 'Medium';
    let confBg = '#e0f2fe';
    let confColor = '#0369a1';
    if (confScore >= 80) {
        confBg = '#dcfce7';
        confColor = '#15803d';
    } else if (confScore < 60) {
        confBg = '#fee2e2';
        confColor = '#b91c1c';
    }
    const confBadge = document.getElementById('resConfidenceBadge');
    confBadge.style.background = confBg;
    confBadge.style.color = confColor;
    confBadge.innerHTML = `<i class="fas fa-gauge-high"></i> Độ tin cậy: ${confScore}% (${confLevel})`;

    // Reasoning
    document.getElementById('resReasoning').innerText = data.reasoning || 'Nhận diện theo cấu trúc cột và tín hiệu ngữ nghĩa dữ liệu.';

    // Suggested Department
    const deptInfo = data.suggested_department || {};
    document.getElementById('resSuggestedDept').innerText = deptInfo.department_name ? `${deptInfo.department_code} — ${deptInfo.department_name}` : 'Chưa xác định phòng ban';
    document.getElementById('resRoutingActionDesc').innerText = data.routing_action === 'AutoRoute' 
        ? 'Dữ liệu đạt ngưỡng tin cậy để đề xuất định tuyến tự động vào quy trình phòng ban.' 
        : 'Cần sự xác nhận của cán bộ trước khi chính thức định tuyến.';

    // Warnings
    const warnBox = document.getElementById('resWarningsBox');
    const warnList = document.getElementById('resWarningsList');
    if (data.warnings && data.warnings.length > 0) {
        warnBox.style.display = 'flex';
        warnList.innerHTML = data.warnings.map(w => `<div>• ${escapeHtml(w)}</div>`).join('');
    } else {
        warnBox.style.display = 'none';
    }

    // Action Box (Phân biệt chắc chắn vs Cần xác nhận)
    const actionBox = document.getElementById('resActionBox');
    actionBox.innerHTML = '';

    // Fast-track đặc quyền cho Dữ liệu Mạng Xã Hội (SocialMediaDataset)
    if (data.detected_data_type === 'SocialMediaDataset') {
        actionBox.innerHTML = `
            <div style="background:linear-gradient(135deg, #eef2ff 0%, #ecfdf5 100%);border:1.5px solid #818cf8;border-radius:var(--agent-radius-md);padding:14px 18px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;width:100%;">
                <div>
                    <div style="font-weight:700;color:#3730a3;font-size:0.92rem;display:flex;align-items:center;gap:6px;">
                        <i class="fas fa-bolt" style="color:#4f46e5;"></i> Luồng Phân tích Thông minh Tự động (One-Click Autonomous Agent)
                    </div>
                    <div style="font-size:0.82rem;color:#4338ca;margin-top:2px;">
                        Dữ liệu Mạng xã hội: AI Agent tự động đọc bài viết/bình luận, phân loại theo từng chủ đề phòng ban và đưa ra giải pháp ra quyết định ngay lập tức (không cần ánh xạ cột hay cổng gateway).
                    </div>
                </div>
                <div style="display:flex;gap:8px;align-items:center;">
                    <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="openJobDetail(${data.job_id})">
                        <i class="fas fa-eye"></i> Xem Job #${data.job_id}
                    </button>
                    <button class="btn-agent btn-agent-primary" id="btnAutoAnalyzeClf_${data.job_id}" onclick="triggerSocialAutoAnalyze(${data.job_id})" style="background:linear-gradient(135deg, #4f46e5 0%, #06b6d4 100%);border:none;font-weight:600;box-shadow:0 3px 8px rgba(79,70,229,0.3);">
                        <i class="fas fa-magic"></i> ⚡ Phân tích & Đưa ra Giải pháp (1-Click)
                    </button>
                </div>
            </div>
        `;
        return;
    }

    const needsConf = data.needs_confirmation || data.is_mixed || jobStatus === 'NeedsConfirmation' || jobStatus === 'Unrecognized';

    if (needsConf) {
        actionBox.innerHTML = `
            <div style="margin-bottom:12px;">
                <strong style="color:var(--agent-amber);display:flex;align-items:center;gap:6px;">
                    <i class="fas fa-hand"></i> Yêu cầu xác nhận từ Cán bộ nhà trường:
                </strong>
                <p style="font-size:0.85rem;margin:6px 0 12px;color:var(--agent-text-secondary);">
                    Do tệp tin chứa dữ liệu hỗn hợp hoặc độ tin cậy chưa đạt ngưỡng tự động, hệ thống yêu cầu bạn xác nhận chính xác loại dữ liệu nghiệp vụ trước khi tiến hành ánh xạ schema.
                </p>
                <div class="row align-items-center">
                    <div class="col-md-7 mb-2">
                        <select id="confirmDataTypeSelect" class="form-control-agent">
                            <option value="">-- Chọn loại dữ liệu nghiệp vụ chính xác --</option>
                            <option value="AdmissionsLead">Hồ sơ Đăng ký Tuyển sinh (AdmissionsLead)</option>
                            <option value="TuitionPayment">Giao dịch Học phí & Thu chi (TuitionPayment)</option>
                            <option value="SemesterGrade">Bảng điểm Học kỳ Sinh viên (SemesterGrade)</option>
                            <option value="StudentAffairsRecord">Hồ sơ Rèn luyện & Học bổng (StudentAffairsRecord)</option>
                            <option value="SocialMediaDataset">Dữ liệu Mạng xã hội / Khảo sát (SocialMediaDataset)</option>
                        </select>
                    </div>
                    <div class="col-md-5 mb-2">
                        <button class="btn-agent btn-agent-primary" onclick="proceedToMapPreviewWithConfirmation(${data.job_id})" style="background:linear-gradient(135deg, #4f46e5 0%, #06b6d4 100%);border:none;box-shadow:0 3px 8px rgba(79,70,229,0.3);font-weight:600;">
                            <i class="fas fa-bolt"></i> Xác nhận & Khởi chạy Phân tích AI
                        </button>
                    </div>
                </div>
            </div>
        `;
    } else {
        actionBox.innerHTML = `
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
                <div>
                    <strong style="color:var(--agent-emerald);"><i class="fas fa-check-circle"></i> Đã nhận diện chắc chắn:</strong>
                    <span style="font-size:0.85rem;color:var(--agent-text-secondary);margin-left:8px;">
                        Tệp tin đáp ứng tiêu chuẩn tự động định tuyến. Bạn có thể tiến hành xem trước cấu hình ánh xạ schema.
                    </span>
                </div>
                <div style="display:flex;gap:8px;">
                    <button class="btn-agent btn-agent-secondary" onclick="openJobDetail(${data.job_id})">
                        <i class="fas fa-eye"></i> Xem chi tiết phiên xử lý
                    </button>
                    <button class="btn-agent btn-agent-primary" onclick="triggerMapPreviewForJob(${data.job_id})">
                        <i class="fas fa-arrow-right"></i> Xem trước Ánh xạ Dữ liệu
                    </button>
                </div>
            </div>
        `;
    }
}

async function proceedToMapPreviewWithConfirmation(jobId) {
    const select = document.getElementById('confirmDataTypeSelect');
    const chosenType = select ? select.value : '';
    if (!chosenType) {
        showToast('Vui lòng chọn loại dữ liệu nghiệp vụ trước khi tiếp tục.', 'warning');
        return;
    }
    if (chosenType === 'SocialMediaDataset') {
        // Dữ liệu Mạng xã hội / Khảo sát: Bỏ qua Schema Mapping, chạy trực tiếp AI phân tích & ra quyết định 1-Click
        triggerSocialAutoAnalyze(jobId);
        return;
    }
    triggerMapPreviewForJob(jobId, chosenType);
}

/* --------------------------------------------------------------------------
   TAB 3: DANH SÁCH & TRANG CHI TIẾT JOB (JOBS & WORKFLOW)
   -------------------------------------------------------------------------- */
function debounceJobFilter() {
    clearTimeout(jobFilterTimeout);
    jobFilterTimeout = setTimeout(() => {
        loadJobs(1);
    }, 350);
}

function resetJobFilter() {
    document.getElementById('jobFilterSearch').value = '';
    document.getElementById('jobFilterStatus').value = '';
    document.getElementById('jobFilterDepartment').value = '';
    loadJobs(1);
}

function changeJobPage(delta) {
    loadJobs(currentJobPage + delta);
}

async function loadJobs(page = 1) {
    currentJobPage = page;
    const limit = 15;
    const offset = (page - 1) * limit;

    const searchKeyword = (document.getElementById('jobFilterSearch').value || '').trim().toLowerCase();
    const status = document.getElementById('jobFilterStatus').value;
    const deptId = document.getElementById('jobFilterDepartment').value;

    let url = `${window.AGENT_CONFIG.endpoints.jobs}?limit=${limit}&offset=${offset}`;
    if (status) url += `&status=${encodeURIComponent(status)}`;
    if (deptId) url += `&department_id=${encodeURIComponent(deptId)}`;

    const tbody = document.getElementById('jobsTableBody');
    tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:30px;color:var(--agent-text-muted);"><i class="fas fa-spinner fa-spin"></i> Đang tải danh sách Job...</td></tr>';

    try {
        const res = await fetch(url);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        if (data.status === 'success' && data.data) {
            let jobs = data.data.jobs || [];

            // Lọc client-side cho ô tìm kiếm keyword nếu backend không lọc trực tiếp
            if (searchKeyword) {
                jobs = jobs.filter(j => 
                    String(j.JobID).includes(searchKeyword) ||
                    (j.FileName && j.FileName.toLowerCase().includes(searchKeyword)) ||
                    (j.DetectedDataType && j.DetectedDataType.toLowerCase().includes(searchKeyword))
                );
            }

            renderJobsTable(jobs, data.data.total !== undefined ? data.data.total : jobs.length, page, limit);
        }
    } catch (err) {
        console.error('Lỗi tải danh sách Job:', err);
        tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:30px;color:var(--agent-rose);">Không thể lấy danh sách Job từ máy chủ.</td></tr>';
    }
}

function renderJobsTable(jobs, total, page, limit) {
    const tbody = document.getElementById('jobsTableBody');
    tbody.innerHTML = '';

    if (!jobs || jobs.length === 0) {
        tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:30px;color:var(--agent-text-muted);">Không tìm thấy phiên xử lý nào phù hợp với bộ lọc.</td></tr>';
        document.getElementById('jobsPaginationInfo').innerText = 'Hiển thị 0 kết quả';
        document.getElementById('btnJobPrevPage').disabled = true;
        document.getElementById('btnJobNextPage').disabled = true;
        return;
    }

    jobs.forEach(j => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
            <td><strong>#${j.JobID}</strong></td>
            <td>
                <div style="font-weight:600;max-width:220px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${escapeHtml(j.FileName)}">
                    ${escapeHtml(j.FileName)}
                </div>
                <div style="font-size:0.75rem;color:var(--agent-text-muted);">${formatBytes(j.FileSize || 0)}</div>
            </td>
            <td><span class="status-badge badge-classified">${escapeHtml(j.DetectedDataType || 'Chưa nhận diện')}</span></td>
            <td>${escapeHtml(j.DepartmentName || '--')}</td>
            <td>${formatStatusBadge(j.Status)}</td>
            <td>
                <span style="color:var(--agent-emerald);font-weight:700;">${j.ValidRecords || 0}</span> / 
                <span style="color:var(--agent-rose);font-weight:700;">${j.ExceptionRecords || 0}</span> / 
                <span style="color:var(--agent-text-muted);">${j.TotalRecords || 0}</span>
            </td>
            <td style="font-size:0.78rem;color:var(--agent-text-muted);">${j.CreatedAt || '--'}</td>
            <td>
                <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="openJobDetail(${j.JobID})">
                    <i class="fas fa-eye"></i> Chi tiết
                </button>
            </td>
        `;
        tbody.appendChild(tr);
    });

    // Cập nhật phân trang
    const totalPages = Math.ceil(total / limit) || 1;
    document.getElementById('jobsPaginationInfo').innerText = `Trang ${page} / ${totalPages} (Tổng cộng ${total} Job)`;
    document.getElementById('btnJobPrevPage').disabled = (page <= 1);
    document.getElementById('btnJobNextPage').disabled = (page >= totalPages);
}

/* --------------------------------------------------------------------------
   CHI TIẾT JOB (JOB DETAIL & WORKFLOW TIMELINE)
   -------------------------------------------------------------------------- */
let currentDetailJobId = null;

async function openJobDetail(jobId) {
    currentDetailJobId = jobId;
    const modal = document.getElementById('jobDetailModal');
    modal.classList.add('open');

    document.getElementById('jdModalJobId').innerText = `#${jobId}`;
    document.getElementById('jdFileName').innerText = 'Đang tải...';
    document.getElementById('jdFileSize').innerText = '--';
    document.getElementById('jdFileHash').innerText = '--';
    document.getElementById('jdStatusBadge').innerHTML = '--';
    document.getElementById('jdCreatedAt').innerText = '--';
    document.getElementById('jdStageDetailsContainer').innerHTML = '<div style="text-align:center;padding:40px;"><i class="fas fa-spinner fa-spin fa-2x" style="color:var(--agent-teal);"></i><p style="margin-top:10px;color:var(--agent-text-muted);">Đang truy xuất thông tin chi tiết phiên xử lý...</p></div>';

    try {
        const res = await fetch(getJobDetailUrl(jobId));
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        if (data.status === 'success' && data.data) {
            renderJobDetailContent(data.data);
        } else {
            document.getElementById('jdStageDetailsContainer').innerHTML = `<div class="alert-card alert-danger">Không thể tải thông tin Job: ${escapeHtml(data.message)}</div>`;
        }
    } catch (err) {
        console.error('Lỗi tải chi tiết Job:', err);
        document.getElementById('jdStageDetailsContainer').innerHTML = '<div class="alert-card alert-danger">Lỗi khi kết nối đến máy chủ để lấy chi tiết phiên xử lý.</div>';
    }
}

function renderJobDetailContent(job) {
    document.getElementById('jdFileName').innerText = job.FileName || '--';
    document.getElementById('jdFileSize').innerText = formatBytes(job.FileSize || 0);
    document.getElementById('jdFileHash').innerText = job.FileHash || '--';
    document.getElementById('jdStatusBadge').innerHTML = formatStatusBadge(job.Status);
    document.getElementById('jdCreatedAt').innerText = job.CreatedAt || '--';

    // Cập nhật 6 nốt timeline
    updatePipelineTimeline(job);

    const container = document.getElementById('jdStageDetailsContainer');
    container.innerHTML = '';

    const clf = job.ClassificationDetails || {};
    const status = job.Status;
    const needsConf = (
        ['NeedsConfirmation', 'MixedDataDetected', 'Unrecognized'].includes(status) ||
        clf.needs_confirmation || clf.is_mixed
    );

    // Khối 1: Thông tin phân loại của AI Agent
    const clfCard = document.createElement('div');
    clfCard.style.cssText = 'padding:16px;background:#f8fafc;border:1px solid var(--agent-border);border-radius:var(--agent-radius-md);margin-bottom:16px;';
    clfCard.innerHTML = `
        <div style="font-weight:700;color:var(--agent-text-main);margin-bottom:8px;display:flex;align-items:center;gap:8px;">
            <i class="fas fa-brain" style="color:var(--agent-teal);"></i>
            Bước 1: Kết quả Nhận diện của AI Agent
        </div>
        <div class="row">
            <div class="col-md-6">
                <div style="font-size:0.82rem;margin-bottom:4px;"><strong>Loại dữ liệu:</strong> ${escapeHtml(job.DetectedDataType || 'Chưa định loại')}</div>
                <div style="font-size:0.82rem;margin-bottom:4px;"><strong>Phòng ban dự kiến:</strong> ${escapeHtml(job.DepartmentName || '--')} (${escapeHtml(job.DepartmentCode || '--')})</div>
                <div style="font-size:0.82rem;margin-bottom:4px;"><strong>Độ tin cậy:</strong> ${Math.round((job.ConfidenceScore || 0) * 100)}%</div>
            </div>
            <div class="col-md-6">
                <div style="font-size:0.82rem;margin-bottom:4px;"><strong>Kênh nạp:</strong> ${escapeHtml(job.SourceChannel || 'Tải lên trực tiếp')}</div>
                <div style="font-size:0.82rem;margin-bottom:4px;"><strong>Dữ liệu nhiều loại:</strong> ${clf.is_mixed ? '<span style="color:var(--agent-amber);font-weight:600;">Có (Cần xác nhận)</span>' : 'Không'}</div>
                <div style="font-size:0.82rem;margin-bottom:4px;"><strong>Yêu cầu xác nhận:</strong> ${needsConf ? '<span style="color:var(--agent-amber);font-weight:600;">Có</span>' : 'Không'}</div>
            </div>
        </div>
        ${clf.reasoning ? `<div style="font-size:0.82rem;margin-top:8px;padding-top:8px;border-top:1px dashed var(--agent-border);color:var(--agent-text-secondary);"><i class="fas fa-lightbulb" style="color:var(--agent-amber);"></i> <em>${escapeHtml(clf.reasoning)}</em></div>` : ''}
    `;
    container.appendChild(clfCard);

    // Kiểm tra có phải dữ liệu mạng xã hội không
    const isSocialJob = Boolean(
        job.SocialDatasetID ||
        job.DetectedDataType === 'SocialMediaDataset' ||
        job.FinalDataType === 'SocialMediaDataset' ||
        (job.ClassificationDetails && job.ClassificationDetails.detected_data_type === 'SocialMediaDataset')
    );

    // Fast-Track Banner dành riêng cho Social Media nếu chưa hoàn tất
    if (isSocialJob && (!job.SocialDatasetID || ['Received', 'Classified', 'NeedsConfirmation', 'PendingMapping'].includes(status))) {
        const fastTrackCard = document.createElement('div');
        fastTrackCard.style.cssText = 'padding:16px 20px;background:linear-gradient(135deg, #eef2ff 0%, #ecfdf5 100%);border:1.5px solid #818cf8;border-radius:var(--agent-radius-md);margin-bottom:16px;box-shadow:0 4px 12px rgba(99,102,241,0.12);';
        fastTrackCard.innerHTML = `
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:12px;">
                <div>
                    <div style="font-weight:700;color:#3730a3;font-size:0.95rem;margin-bottom:4px;display:flex;align-items:center;gap:8px;">
                        <i class="fas fa-bolt" style="color:#4f46e5;"></i> Luồng Tự Động Hóa 1-Click (Autonomous Social Agent)
                    </div>
                    <div style="font-size:0.82rem;color:#4338ca;">
                        Dữ liệu Mạng xã hội/Khảo sát không cần ánh xạ cấu trúc bảng hay cổng kết nối Gateway. AI Agent sẽ tự động nạp bài viết/bình luận, phân loại theo từng chủ đề phòng ban và đưa ra giải pháp xử lý cụ thể.
                    </div>
                </div>
                <button class="btn-agent btn-agent-primary" id="btnAutoAnalyze_${job.JobID}" onclick="triggerSocialAutoAnalyze(${job.JobID})" style="background:linear-gradient(135deg, #4f46e5 0%, #06b6d4 100%);padding:10px 18px;font-weight:600;font-size:0.9rem;border:none;box-shadow:0 4px 10px rgba(79,70,229,0.3);">
                    <i class="fas fa-magic"></i> ⚡ Phân tích & Đưa ra Giải pháp Tự động
                </button>
            </div>
        `;
        container.appendChild(fastTrackCard);
    }

    // Khối 2: Nếu cần xác nhận loại dữ liệu (Áp dụng cho dữ liệu bảng biểu, không bắt buộc SocialJob)
    if (!isSocialJob && needsConf && !['Validated', 'PartiallyValid', 'Completed'].includes(status)) {
        const confBox = document.createElement('div');
        confBox.style.cssText = 'padding:16px;background:#fffbeb;border:1px solid #fde68a;border-radius:var(--agent-radius-md);margin-bottom:16px;';
        confBox.innerHTML = `
            <div style="font-weight:700;color:#92400e;display:flex;align-items:center;gap:8px;margin-bottom:8px;">
                <i class="fas fa-hand"></i> Yêu cầu Xác nhận Loại Dữ liệu từ Cán bộ
            </div>
            <p style="font-size:0.85rem;color:#78350f;margin-bottom:12px;">
                Tệp tin chứa dữ liệu nhiều loại hoặc độ tin cậy chưa đạt mức tự động. Vui lòng xác nhận loại dữ liệu nghiệp vụ chính xác trước khi tạo ánh xạ schema:
            </p>
            <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;">
                <select id="jdConfirmDataTypeSelect" class="form-control-agent" style="max-width:320px;">
                    <option value="">-- Chọn loại dữ liệu nghiệp vụ chính xác --</option>
                    <option value="AdmissionsLead">Hồ sơ Đăng ký Tuyển sinh (AdmissionsLead)</option>
                    <option value="TuitionPayment">Giao dịch Học phí & Thu chi (TuitionPayment)</option>
                    <option value="SemesterGrade">Bảng điểm Học kỳ Sinh viên (SemesterGrade)</option>
                    <option value="StudentAffairsRecord">Hồ sơ Rèn luyện & Học bổng (StudentAffairsRecord)</option>
                    <option value="SocialMediaDataset">Dữ liệu Mạng xã hội / Khảo sát (SocialMediaDataset)</option>
                </select>
                <button class="btn-agent btn-agent-primary btn-agent-sm" onclick="confirmAndPreviewJobMapping(${job.JobID})">
                    <i class="fas fa-check"></i> Xác nhận & Xem ánh xạ
                </button>
                <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="confirmAndValidateJob(${job.JobID})">
                    <i class="fas fa-check-double"></i> Xác nhận & Kiểm tra dữ liệu
                </button>
            </div>
        `;
        container.appendChild(confBox);
    }

    // Khối 3: Kết quả kiểm tra dữ liệu & Ngoại lệ (Validation Engine) - Chỉ áp dụng cho dữ liệu dạng bảng (không áp dụng Social)
    if (!isSocialJob && (job.TotalRecords > 0 || ['Validated', 'PartiallyValid', 'Completed', 'Failed'].includes(job.Status))) {
        const valCard = document.createElement('div');
        valCard.style.cssText = 'padding:16px;background:#f8fafc;border:1px solid var(--agent-border);border-radius:var(--agent-radius-md);margin-bottom:16px;';
        valCard.innerHTML = `
            <div style="font-weight:700;color:var(--agent-text-main);margin-bottom:8px;display:flex;align-items:center;gap:8px;">
                <i class="fas fa-shield-check" style="color:var(--agent-indigo);"></i>
                Bước 3: Kết quả Kiểm tra Dữ liệu (Validation Engine)
            </div>
            <div class="row">
                <div class="col-md-4">
                    <div style="font-size:0.82rem;"><strong>Tổng số bản ghi:</strong> ${job.TotalRecords || 0}</div>
                </div>
                <div class="col-md-4">
                    <div style="font-size:0.82rem;color:var(--agent-emerald);"><strong>Bản ghi hợp lệ:</strong> ${job.ValidRecords || 0}</div>
                </div>
                <div class="col-md-4">
                    <div style="font-size:0.82rem;color:var(--agent-rose);"><strong>Bản ghi cần xem xét / lỗi:</strong> ${job.ExceptionRecords || 0}</div>
                </div>
            </div>
            ${job.ErrorMessage ? `<div style="font-size:0.82rem;margin-top:8px;color:var(--agent-rose);background:#fee2e2;padding:8px 12px;border-radius:6px;"><i class="fas fa-circle-exclamation"></i> ${escapeHtml(job.ErrorMessage)}</div>` : ''}
        `;
        container.appendChild(valCard);
    }

    // Khối 4: Tích hợp Excel Agent hoặc Social Agent (nếu có)
    if (job.ExcelFileID) {
        const excelCard = document.createElement('div');
        excelCard.style.cssText = 'padding:14px 18px;background:#f0fdfa;border:1px solid var(--agent-teal-border);border-radius:var(--agent-radius-md);margin-bottom:16px;display:flex;justify-content:space-between;align-items:center;';
        excelCard.innerHTML = `
            <div>
                <strong style="color:var(--agent-teal);"><i class="fas fa-file-excel"></i> Đã đồng bộ với Phân tích Excel & Trợ lý Chat</strong>
                <div style="font-size:0.8rem;color:var(--agent-text-secondary);">Mã tệp Excel #${job.ExcelFileID}. Bạn có thể đặt câu hỏi phân tích dữ liệu trực tiếp với AI.</div>
            </div>
            <a href="/ai/dashboard" class="btn-agent btn-agent-primary btn-agent-sm" target="_blank">
                <i class="fas fa-comments"></i> Mở Chat Excel
            </a>
        `;
        container.appendChild(excelCard);
    }

    // Khối 4b: Tích hợp Social Agent nếu là dữ liệu Mạng xã hội / Khảo sát
    if (isSocialJob) {
        renderSocialResultsBlock(job, container);
    }

    // Khối 5: Thông tin Phê duyệt Nghiệp vụ (Chỉ áp dụng cho dữ liệu dạng bảng có phê duyệt, không áp dụng cho Social)
    if (!isSocialJob) {
        const approvals = job.approval_requests || job.ApprovalRequests || [];
        const requiresApproval = (job.DetectedDataType === 'SemesterGrade' || approvals.length > 0 || ['PendingApproval', 'PendingApprovalWithExceptions'].includes(status));

        if (requiresApproval || approvals.length > 0) {
            const apprCard = document.createElement('div');
            apprCard.style.cssText = 'padding:16px;background:#ffffff;border:1px solid var(--agent-indigo);border-radius:var(--agent-radius-md);margin-bottom:16px;box-shadow:0 2px 8px rgba(79,70,229,0.08);';

            let apprRowsHtml = '';
            if (approvals.length > 0) {
                approvals.forEach(a => {
                    const isPending = (a.Status === 'Pending');
                    const requester = a.RequesterFullName || a.RequesterUsername || (a.RequestedBy ? `Người dùng #${a.RequestedBy}` : '--');
                    const approver = a.ApproverFullName || a.ApproverUsername || (a.ApprovedBy ? `Người dùng #${a.ApprovedBy}` : (isPending ? '<em style="color:var(--agent-amber);">Đang chờ thẩm định</em>' : '--'));
                    const decidedTime = a.DecidedAt || a.ApprovedAt || '--';
                    const comments = a.Comments ? `<div style="font-size:0.75rem;color:var(--agent-text-secondary);margin-top:2px;"><em>Ý kiến: ${escapeHtml(a.Comments)}</em></div>` : '';
                    const reason = a.Reason ? `<div style="font-size:0.78rem;color:var(--agent-text-muted);">${escapeHtml(a.Reason)}</div>` : '';

                    apprRowsHtml += `
                        <tr>
                            <td><strong>#${a.ApprovalID}</strong></td>
                            <td>
                                <strong>${escapeHtml(formatApprovalActionType(a.ActionType || 'GradeImportApproval'))}</strong>
                                ${reason}
                            </td>
                            <td>${formatApprovalStatusBadge(a.Status)}</td>
                            <td>${escapeHtml(requester)}</td>
                            <td>
                                ${approver}
                                ${comments}
                            </td>
                            <td style="font-size:0.75rem;color:var(--agent-text-muted);">
                                <div>Yêu cầu: ${a.RequestedAt || '--'}</div>
                                ${decidedTime !== '--' ? `<div>Quyết định: ${decidedTime}</div>` : ''}
                            </td>
                            <td>
                                ${isPending ? `
                                    <div style="display:flex;gap:4px;flex-wrap:wrap;">
                                        <button class="btn-agent btn-agent-primary btn-agent-sm" onclick="openApproveModal(${a.ApprovalID})">
                                            <i class="fas fa-check"></i> Duyệt
                                        </button>
                                        <button class="btn-agent btn-agent-danger btn-agent-sm" onclick="openRejectModal(${a.ApprovalID})">
                                            <i class="fas fa-xmark"></i> Từ chối
                                        </button>
                                    </div>
                                ` : `<span style="font-size:0.78rem;color:var(--agent-text-muted);"><i class="fas fa-lock"></i> Đã kết thúc</span>`}
                            </td>
                        </tr>
                    `;
                });
            }

            apprCard.innerHTML = `
                <div style="font-weight:700;color:var(--agent-indigo);margin-bottom:10px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
                    <div style="display:flex;align-items:center;gap:8px;">
                        <i class="fas fa-signature"></i>
                        Bước 5: Trạng thái & Yêu cầu Phê duyệt Nghiệp vụ
                    </div>
                    <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="switchTab('approvals'); closeModal('jobDetailModal');">
                        <i class="fas fa-arrow-up-right-from-square"></i> Mở trang Phê duyệt
                    </button>
                </div>

                ${approvals.length > 0 ? `
                    <div class="agent-table-wrap" style="max-height:220px;overflow-y:auto;border:1px solid var(--agent-border);border-radius:6px;">
                        <table class="agent-table" style="font-size:0.82rem;margin-bottom:0;">
                            <thead>
                                <tr>
                                    <th>Mã YC</th>
                                    <th>Nội dung</th>
                                    <th>Trạng thái</th>
                                    <th>Người đề nghị</th>
                                    <th>Người duyệt</th>
                                    <th>Thời gian</th>
                                    <th>Thao tác</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${apprRowsHtml}
                            </tbody>
                        </table>
                    </div>
                ` : `
                    <div style="font-size:0.85rem;color:var(--agent-amber);background:#fffbeb;padding:10px 14px;border-radius:6px;border:1px solid #fde68a;">
                        <i class="fas fa-info-circle"></i>
                        Dữ liệu điểm số học kỳ bắt buộc phải có phê duyệt từ cấp quản lý trước khi đồng bộ. Yêu cầu phê duyệt sẽ được tạo tự động khi thực thi quy trình ở Bước 4.
                    </div>
                `}
            `;
            container.appendChild(apprCard);
        } else {
            const naNotice = document.createElement('div');
            naNotice.style.cssText = 'padding:10px 14px;background:#f8fafc;border:1px dashed var(--agent-border);border-radius:var(--agent-radius-md);margin-bottom:16px;font-size:0.82rem;color:var(--agent-text-secondary);display:flex;align-items:center;gap:8px;';
            naNotice.innerHTML = `
                <i class="fas fa-circle-check" style="color:var(--agent-emerald);"></i>
                <span><strong>Bước 5: Phê duyệt nghiệp vụ:</strong> Phiên tiếp nhận này thuộc phân hệ <em>${escapeHtml(job.DetectedDataType || 'dữ liệu thông thường')}</em>, không yêu cầu phê duyệt độc lập (Không áp dụng). Dữ liệu sẵn sàng chuyển giao tiếp sang Bước 6.</span>
            `;
            container.appendChild(naNotice);
        }
    }

    // Nạp nút thao tác ở footer
    renderJobDetailFooterActions(job);
}

function renderSocialResultsBlock(job, container) {
    const card = document.createElement('div');
    card.className = 'social-results-card';
    card.style.cssText = 'padding:16px 18px;background:#ffffff;border:1px solid var(--agent-indigo);border-radius:var(--agent-radius-md);margin-bottom:16px;box-shadow:0 2px 8px rgba(79,70,229,0.08);';

    const header = document.createElement('div');
    header.style.cssText = 'display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;padding-bottom:10px;border-bottom:1px solid var(--agent-border);flex-wrap:wrap;gap:8px;';
    header.innerHTML = `
        <div style="font-weight:700;color:var(--agent-indigo);font-size:0.95rem;display:flex;align-items:center;gap:8px;">
            <i class="fas fa-chart-line"></i> Kết quả Phân tích Mạng Xã hội (Social Analytics Agent)
        </div>
        <div id="socialStatusBadgeContainer_${job.JobID}">
            <span class="status-badge badge-pending"><i class="fas fa-spinner fa-spin"></i> Đang tải dữ liệu...</span>
        </div>
    `;
    card.appendChild(header);

    const bodyContainer = document.createElement('div');
    bodyContainer.id = `socialResultsBody_${job.JobID}`;
    bodyContainer.innerHTML = `
        <div style="text-align:center;padding:24px;color:var(--agent-text-secondary);font-size:0.85rem;">
            <i class="fas fa-spinner fa-spin fa-2x" style="color:var(--agent-indigo);margin-bottom:8px;display:block;"></i>
            Đang tải dữ liệu phân tích cảm xúc, xu hướng và khuyến nghị...
        </div>
    `;
    card.appendChild(bodyContainer);
    container.appendChild(card);

    // Lấy URL từ helper đã cấu hình trong AGENT_CONFIG
    const urlHelper = (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && typeof window.AGENT_CONFIG.endpoints.getSocialResultsUrl === 'function')
        ? window.AGENT_CONFIG.endpoints.getSocialResultsUrl
        : (id) => `/api/v1/agent/ingestion/jobs/${id}/social-results`;
    const url = urlHelper(job.JobID);

    fetch(url)
        .then(async (res) => {
            if (!res.ok) {
                let errText = `HTTP ${res.status}`;
                try {
                    const errJson = await res.json();
                    if (errJson.message) errText = errJson.message;
                } catch(e) {}
                throw new Error(errText);
            }
            return res.json();
        })
        .then((payload) => {
            const badgeContainer = document.getElementById(`socialStatusBadgeContainer_${job.JobID}`);
            const body = document.getElementById(`socialResultsBody_${job.JobID}`);
            if (!body) return;

            if (payload.status !== 'success' || !payload.data) {
                if (badgeContainer) {
                    badgeContainer.innerHTML = '<span class="status-badge badge-failed"><i class="fas fa-circle-xmark"></i> Không có dữ liệu</span>';
                }
                body.innerHTML = `
                    <div style="font-size:0.85rem;color:var(--agent-rose);background:#fee2e2;padding:12px;border-radius:6px;">
                        <i class="fas fa-circle-exclamation"></i> ${escapeHtml(payload.message || 'Không tìm thấy dữ liệu phân tích mạng xã hội.')}
                    </div>
                `;
                return;
            }

            const data = payload.data;
            const status = data.analysis_status || 'Pending';
            const isPartial = (status === 'Partial');
            const isAnalyzed = (status === 'Analyzed' || isPartial);

            // Cập nhật Badge trạng thái
            if (badgeContainer) {
                if (status === 'Analyzed') {
                    badgeContainer.innerHTML = '<span class="status-badge badge-completed"><i class="fas fa-circle-check"></i> Đã phân tích</span>';
                } else if (isPartial) {
                    badgeContainer.innerHTML = '<span class="status-badge badge-warning" style="background:#fef3c7;color:#b45309;"><i class="fas fa-triangle-exclamation"></i> Phân tích một phần</span>';
                } else if (status === 'Analyzing') {
                    badgeContainer.innerHTML = '<span class="status-badge" style="background:#e0e7ff;color:#4338ca;"><i class="fas fa-spinner fa-spin"></i> Đang phân tích</span>';
                } else if (status === 'Imported' || status === 'Pending') {
                    badgeContainer.innerHTML = '<span class="status-badge badge-received"><i class="fas fa-inbox"></i> Chờ phân tích</span>';
                } else {
                    badgeContainer.innerHTML = `<span class="status-badge badge-failed"><i class="fas fa-circle-xmark"></i> ${escapeHtml(status)}</span>`;
                }
            }

            // Nếu chưa phân tích hoặc chưa liên kết bộ dữ liệu
            if (!isAnalyzed && !data.sentiment_results && !data.trend_results && (!data.recommendations || data.recommendations.length === 0)) {
                body.innerHTML = `
                    <div style="background:linear-gradient(135deg, #f8fafc 0%, #eef2ff 100%);border:2px dashed #818cf8;padding:24px 20px;border-radius:10px;text-align:center;">
                        <i class="fas fa-brain fa-3x" style="color:#4f46e5;margin-bottom:12px;display:block;"></i>
                        <div style="font-size:1.05rem;font-weight:700;color:#1e1b4b;margin-bottom:6px;">
                            Bộ dữ liệu Mạng Xã Hội / Khảo Sát (#${job.JobID})
                        </div>
                        <div style="font-size:0.85rem;color:#4338ca;max-width:580px;margin:0 auto 16px;line-height:1.5;">
                            Tệp tin đã được AI Agent tiếp nhận và nhận diện thành công. Bạn không cần cấu hình ánh xạ cột hay kiểm tra dữ liệu dạng bảng. Hãy nhấn nút dưới đây để AI tự động trích xuất bài viết & chuỗi bình luận, phân tích cảm xúc, xác định chủ đề giáo dục và đưa ra giải pháp điều hành cụ thể.
                        </div>
                        <button class="btn-agent btn-agent-primary" id="btnAutoAnalyzeEmpty_${job.JobID}" onclick="triggerSocialAutoAnalyze(${job.JobID})" style="background:linear-gradient(135deg, #4f46e5 0%, #06b6d4 100%);border:none;padding:12px 24px;font-size:0.95rem;font-weight:600;box-shadow:0 4px 12px rgba(79,70,229,0.35);">
                            <i class="fas fa-magic"></i> ⚡ Khởi chạy Phân tích & Ra Quyết định Ngay (1-Click)
                        </button>
                    </div>
                `;
                return;
            }

            // Xây dựng 4 khối giao diện
            let html = '';

            // Cảnh báo nếu phân tích một phần
            if (isPartial) {
                html += `
                    <div style="font-size:0.8rem;background:#fffbeb;border:1px solid #fde68a;color:#92400e;padding:8px 12px;border-radius:6px;margin-bottom:14px;display:flex;align-items:center;gap:6px;">
                        <i class="fas fa-triangle-exclamation"></i>
                        <span>Một số batch phân tích gặp lỗi quá tải/quota từ mô hình; kết quả dưới đây được tổng hợp trên các bài viết và bình luận đã phân tích thành công.</span>
                    </div>
                `;
            }

            // KHỐI 1: THỐNG KÊ CẢM XÚC
            html += `
                <div style="margin-bottom:18px;">
                    <div style="font-size:0.85rem;font-weight:700;color:var(--agent-text-main);margin-bottom:8px;display:flex;align-items:center;gap:6px;">
                        <i class="fas fa-smile" style="color:var(--agent-emerald);"></i> 1. Phân bổ Cảm xúc Cộng đồng
                    </div>
            `;
            if (!data.sentiment_results) {
                html += `
                    <div style="font-size:0.8rem;color:var(--agent-text-muted);background:#f8fafc;padding:10px 12px;border-radius:6px;border:1px dashed var(--agent-border);">
                        <i class="fas fa-info-circle"></i> Chưa có dữ liệu phân tích cảm xúc (Bước 2).
                    </div>
                </div>`;
            } else {
                const sent = data.sentiment_results;
                const posCount = sent.PositiveCount || 0;
                const negCount = sent.NegativeCount || 0;
                const neuCount = sent.NeutralCount || 0;
                const totalSent = posCount + negCount + neuCount;
                const posPct = totalSent > 0 ? Math.round((posCount / totalSent) * 100) : (sent.PositiveRatio ? Math.round(sent.PositiveRatio * 100) : 0);
                const negPct = totalSent > 0 ? Math.round((negCount / totalSent) * 100) : (sent.NegativeRatio ? Math.round(sent.NegativeRatio * 100) : 0);
                const neuPct = totalSent > 0 ? Math.round((neuCount / totalSent) * 100) : (sent.NeutralRatio ? Math.round(sent.NeutralRatio * 100) : 0);

                html += `
                    <div class="row" style="margin-bottom:8px;">
                        <div class="col-md-4">
                            <div style="padding:10px;background:#ecfdf5;border:1px solid #a7f3d0;border-radius:6px;text-align:center;">
                                <div style="font-size:0.75rem;color:#065f46;font-weight:600;">TÍCH CỰC</div>
                                <div style="font-size:1.3rem;font-weight:700;color:#047857;">${posCount} <span style="font-size:0.8rem;font-weight:400;">(${posPct}%)</span></div>
                            </div>
                        </div>
                        <div class="col-md-4">
                            <div style="padding:10px;background:#fef2f2;border:1px solid #fecaca;border-radius:6px;text-align:center;">
                                <div style="font-size:0.75rem;color:#991b1b;font-weight:600;">TIÊU CỰC</div>
                                <div style="font-size:1.3rem;font-weight:700;color:#b91c1c;">${negCount} <span style="font-size:0.8rem;font-weight:400;">(${negPct}%)</span></div>
                            </div>
                        </div>
                        <div class="col-md-4">
                            <div style="padding:10px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;text-align:center;">
                                <div style="font-size:0.75rem;color:#475569;font-weight:600;">TRUNG TÍNH</div>
                                <div style="font-size:1.3rem;font-weight:700;color:#334155;">${neuCount} <span style="font-size:0.8rem;font-weight:400;">(${neuPct}%)</span></div>
                            </div>
                        </div>
                    </div>
                    ${sent.SummaryText ? `<div style="font-size:0.8rem;color:var(--agent-text-secondary);font-style:italic;background:#f8fafc;padding:6px 10px;border-radius:4px;"><i class="fas fa-info-circle"></i> ${escapeHtml(sent.SummaryText)}</div>` : ''}
                </div>`;
            }

            // KHỐI 2: PHÂN BỔ 6 CHỦ ĐỀ GIÁO DỤC
            const topics = data.topic_results || [];
            html += `
                <div style="margin-bottom:18px;">
                    <div style="font-size:0.85rem;font-weight:700;color:var(--agent-text-main);margin-bottom:8px;display:flex;align-items:center;gap:6px;">
                        <i class="fas fa-layer-group" style="color:var(--agent-indigo);"></i> 2. Phân loại theo Chủ đề Giáo dục
                    </div>
            `;
            if (topics.length === 0) {
                html += `<div style="font-size:0.8rem;color:var(--agent-text-muted);">Chưa có dữ liệu phân loại chủ đề.</div>`;
            } else {
                html += `
                    <div style="overflow-x:auto;">
                        <table class="table-agent" style="font-size:0.8rem;margin-bottom:0;">
                            <thead>
                                <tr>
                                    <th>Chủ đề giáo dục</th>
                                    <th>Bài viết / Bình luận</th>
                                    <th>Tích cực</th>
                                    <th>Tiêu cực</th>
                                    <th>Mức rủi ro</th>
                                    <th>Từ khóa nổi bật</th>
                                </tr>
                            </thead>
                            <tbody>
                `;
                topics.forEach(t => {
                    const rLevel = t.RiskLevel || 'Low';
                    let rBadge = '<span class="status-badge badge-completed" style="font-size:0.7rem;">Thấp</span>';
                    if (rLevel === 'High') rBadge = '<span class="status-badge badge-failed" style="font-size:0.7rem;">Cao</span>';
                    else if (rLevel === 'Medium') rBadge = '<span class="status-badge badge-warning" style="background:#fef3c7;color:#b45309;font-size:0.7rem;">Trung bình</span>';

                    html += `
                        <tr>
                            <td><strong>${escapeHtml(t.TopicName || 'Khác')}</strong></td>
                            <td>${(t.PostCount || 0) + (t.CommentCount || 0)} <span style="color:var(--agent-text-muted);font-size:0.72rem;">(P:${t.PostCount || 0}, C:${t.CommentCount || 0})</span></td>
                            <td style="color:#047857;font-weight:600;">${t.PositiveCount || 0}</td>
                            <td style="color:#b91c1c;font-weight:600;">${t.NegativeCount || 0}</td>
                            <td>${rBadge}</td>
                            <td style="font-size:0.75rem;color:var(--agent-text-muted);">${escapeHtml(t.TopKeywords || '--')}</td>
                        </tr>
                    `;
                });
                html += `
                            </tbody>
                        </table>
                    </div>
                `;
            }
            html += `</div>`;

            // KHỐI 3: XU HƯỚNG & TÍN HIỆU RỦI RO
            html += `
                <div style="margin-bottom:18px;">
                    <div style="font-size:0.85rem;font-weight:700;color:var(--agent-text-main);margin-bottom:8px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;">
                        <span style="display:flex;align-items:center;gap:6px;">
                            <i class="fas fa-triangle-exclamation" style="color:var(--agent-amber);"></i> 3. Xu hướng Thảo luận & Tín hiệu Rủi ro
                        </span>
            `;

            if (!data.trend_results) {
                html += `
                        <span style="font-size:0.78rem;color:var(--agent-text-muted);font-weight:600;">
                            Biến động: Chưa phân tích
                        </span>
                    </div>
                    <div style="font-size:0.8rem;color:var(--agent-text-muted);background:#f8fafc;padding:10px 12px;border-radius:6px;border:1px dashed var(--agent-border);">
                        <i class="fas fa-info-circle"></i> Chưa thực hiện phân tích xu hướng và tín hiệu rủi ro (Bước 3).
                    </div>
                </div>`;
            } else {
                const trend = data.trend_results;
                const timeStats = trend.time_stats || {};
                const riskSignals = trend.risk_signals || [];
                let trendDirLabel = 'Ổn định';
                let trendDirColor = 'var(--agent-text-secondary)';
                if (timeStats.trend_direction === 'Increasing_Negative') {
                    trendDirLabel = 'Tiêu cực có xu hướng gia tăng';
                    trendDirColor = 'var(--agent-rose)';
                } else if (timeStats.trend_direction === 'Decreasing_Negative') {
                    trendDirLabel = 'Tiêu cực có xu hướng suy giảm';
                    trendDirColor = 'var(--agent-emerald)';
                }

                html += `
                        <span style="font-size:0.78rem;color:${trendDirColor};font-weight:600;">
                            Biến động: ${trendDirLabel} (${trend.time_granularity || 'Ngày'})
                        </span>
                    </div>
                `;

                if (riskSignals.length === 0) {
                    html += `
                        <div style="font-size:0.8rem;color:var(--agent-emerald);background:#f0fdf4;border:1px solid #bbf7d0;padding:8px 12px;border-radius:6px;">
                            <i class="fas fa-shield-check"></i> Không phát hiện tín hiệu rủi ro truyền thông bất thường trên bộ dữ liệu này.
                        </div>
                    `;
                } else {
                    html += `<div style="display:flex;flex-direction:column;gap:8px;">`;
                    riskSignals.forEach(r => {
                        const isHigh = (r.priority === 'High');
                        const priBadge = isHigh
                            ? '<span class="status-badge badge-failed" style="font-size:0.7rem;"><i class="fas fa-bolt"></i> Ưu tiên Cao</span>'
                            : '<span class="status-badge badge-warning" style="background:#fef3c7;color:#b45309;font-size:0.7rem;"><i class="fas fa-circle-exclamation"></i> Ưu tiên Vừa</span>';
                        const confLabel = r.confidence === 'High' ? 'Độ tin cậy cao' : (r.confidence === 'Medium' ? 'Độ tin cậy vừa' : 'Độ tin cậy thấp (Mẫu nhỏ)');

                        html += `
                            <div style="padding:10px 12px;background:#ffffff;border:1px solid ${isHigh ? '#fca5a5' : '#fde68a'};border-left:4px solid ${isHigh ? 'var(--agent-rose)' : 'var(--agent-amber)'};border-radius:4px;">
                                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;flex-wrap:wrap;gap:4px;">
                                    <strong style="font-size:0.82rem;color:var(--agent-text-main);">${escapeHtml(r.topic || 'Chủ đề')}</strong>
                                    <div style="display:flex;gap:6px;align-items:center;">
                                        ${priBadge}
                                        <span style="font-size:0.7rem;color:var(--agent-text-muted);background:#f1f5f9;padding:2px 6px;border-radius:3px;">${escapeHtml(confLabel)}</span>
                                    </div>
                                </div>
                                <div style="font-size:0.78rem;color:var(--agent-text-main);margin-bottom:2px;">
                                    <strong>Bằng chứng:</strong> ${escapeHtml(r.evidence || '')}
                                </div>
                                ${r.note ? `<div style="font-size:0.72rem;color:var(--agent-amber);font-style:italic;">${escapeHtml(r.note)}</div>` : ''}
                            </div>
                        `;
                    });
                    html += `</div>`;
                }
                html += `</div>`;
            }

            // KHỐI 4: BẢNG HỖ TRỢ RA QUYẾT ĐỊNH & ĐIỀU PHỐI PHÒNG BAN (Decision Support Agent)
            const ds = data.decision_support;
            const decisions = (ds && ds.decisions && ds.decisions.length > 0) ? ds.decisions : null;
            const recs = data.recommendations || [];

            html += `
                <div>
                    <div style="font-size:0.9rem;font-weight:700;color:var(--agent-indigo);margin-bottom:12px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
                        <span style="display:flex;align-items:center;gap:6px;">
                            <i class="fas fa-brain"></i> 4. Bảng Hỗ trợ Ra Quyết định & Phân phối Phòng ban (Decision Support Board)
                        </span>
                        <span style="font-size:0.75rem;background:#e0e7ff;color:#4338ca;padding:3px 10px;border-radius:12px;font-weight:600;">
                            ${decisions ? `${decisions.length} Quyết định đề xuất` : `${recs.length} Khuyến nghị`}
                        </span>
                    </div>
            `;

            if (decisions && decisions.length > 0) {
                html += `<div style="display:flex;flex-direction:column;gap:12px;">`;
                decisions.forEach((d, idx) => {
                    const pri = d.priority || 'Medium';
                    const isHigh = (pri === 'High');
                    const isLow = (pri === 'Low');
                    const priColor = isHigh ? 'var(--agent-rose)' : (isLow ? 'var(--agent-emerald)' : 'var(--agent-amber)');
                    const priBg = isHigh ? '#fee2e2' : (isLow ? '#dcfce7' : '#fef3c7');
                    const priIcon = isHigh ? 'fa-bolt' : (isLow ? 'fa-check' : 'fa-circle-info');
                    const dept = d.target_department || 'Chung';
                    const timeframe = d.timeframe || 'Trong tháng';
                    const proposals = Array.isArray(d.proposals) ? d.proposals : [];
                    const citations = Array.isArray(d.evidence_citations) ? d.evidence_citations : [];

                    html += `
                        <div style="padding:14px 16px;background:#ffffff;border:1px solid var(--agent-border);border-left:4px solid ${priColor};border-radius:8px;box-shadow:0 1px 4px rgba(0,0,0,0.04);">
                            <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:8px;flex-wrap:wrap;gap:6px;">
                                <div style="font-weight:700;font-size:0.9rem;color:var(--agent-text-main);">
                                    <span style="color:var(--agent-indigo);">#${idx + 1}.</span> ${escapeHtml(d.title || 'Quyết định hành động')}
                                </div>
                                <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                                    <span style="font-size:0.72rem;background:#e0e7ff;color:#3730a3;padding:3px 10px;border-radius:12px;font-weight:700;">
                                        <i class="fas fa-building"></i> ${escapeHtml(dept)}
                                    </span>
                                    <span style="font-size:0.72rem;background:${priBg};color:${priColor};padding:3px 10px;border-radius:12px;font-weight:700;">
                                        <i class="fas ${priIcon}"></i> Ưu tiên: ${escapeHtml(pri)}
                                    </span>
                                    <span style="font-size:0.72rem;background:#f1f5f9;color:var(--agent-text-muted);padding:3px 10px;border-radius:12px;">
                                        <i class="fas fa-clock"></i> ${escapeHtml(timeframe)}
                                    </span>
                                </div>
                            </div>

                            ${d.rationale ? `
                                <div style="font-size:0.8rem;color:var(--agent-text-main);background:#f8fafc;padding:10px 12px;border-radius:6px;margin-bottom:10px;border-left:3px solid var(--agent-indigo);line-height:1.45;">
                                    <strong><i class="fas fa-lightbulb" style="color:var(--agent-amber);"></i> Căn cứ nghiệp vụ của AI Agent:</strong> ${escapeHtml(d.rationale)}
                                </div>
                            ` : ''}

                            ${proposals.length > 0 ? `
                                <div style="margin-bottom:10px;">
                                    <div style="font-size:0.75rem;font-weight:700;color:var(--agent-indigo);text-transform:uppercase;margin-bottom:4px;display:flex;align-items:center;gap:4px;">
                                        <i class="fas fa-list-check"></i> Giải pháp hành động cụ thể:
                                    </div>
                                    <ul style="margin:0;padding-left:20px;font-size:0.8rem;color:var(--agent-text-main);line-height:1.5;">
                                        ${proposals.map(act => `<li>${escapeHtml(act)}</li>`).join('')}
                                    </ul>
                                </div>
                            ` : ''}

                            ${citations.length > 0 ? `
                                <div style="background:#f8fafc;border:1px dashed var(--agent-border);padding:8px 12px;border-radius:6px;margin-bottom:8px;">
                                    <div style="font-size:0.72rem;font-weight:700;color:var(--agent-text-secondary);text-transform:uppercase;margin-bottom:6px;display:flex;align-items:center;gap:4px;">
                                        <i class="fas fa-quote-left" style="color:var(--agent-indigo);"></i> Bằng chứng trích dẫn từ bài viết / bình luận (${citations.length}):
                                    </div>
                                    <div style="display:flex;flex-direction:column;gap:4px;">
                                        ${citations.map(c => `
                                            <div style="font-size:0.75rem;color:var(--agent-text-main);padding-left:8px;border-left:2px solid var(--agent-teal);">
                                                <span style="font-weight:600;color:var(--agent-indigo);">${c.item_type === 'comment' ? 'Bình luận' : 'Bài viết'} #${c.item_id || '--'}:</span>
                                                <em>"${escapeHtml(c.snippet || '')}"</em>
                                                <span style="font-size:0.7rem;color:var(--agent-text-muted);margin-left:6px;">(${escapeHtml(c.topic || '')} • Cảm xúc: ${escapeHtml(c.sentiment || '')} • Tương tác: ${c.engagement || 0})</span>
                                            </div>
                                        `).join('')}
                                    </div>
                                </div>
                            ` : ''}

                            <div style="display:flex;justify-content:flex-end;align-items:center;gap:8px;margin-top:6px;padding-top:6px;border-top:1px solid #f1f5f9;">
                                <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="showToast('Đã lưu ghi chú cho quyết định #${idx + 1}.', 'info')">
                                    <i class="fas fa-bookmark"></i> Lưu theo dõi
                                </button>
                                <button class="btn-agent btn-agent-primary btn-agent-sm" onclick="showToast('Đã ghi nhận kế hoạch triển khai cho phòng ban ${escapeHtml(dept)}.', 'success')">
                                    <i class="fas fa-paper-plane"></i> Chuyển giao phòng ban
                                </button>
                            </div>
                        </div>
                    `;
                });
                html += `</div>`;
            } else if (recs.length > 0) {
                html += `<div style="display:flex;flex-direction:column;gap:10px;">`;
                recs.forEach((rec, idx) => {
                    const pri = rec.Priority || rec.priority || 'Medium';
                    const priColor = pri === 'High' ? 'var(--agent-rose)' : (pri === 'Low' ? 'var(--agent-emerald)' : 'var(--agent-amber)');
                    const dept = rec.TargetDepartment || rec.target_department || 'Chung';
                    const timef = rec.Timeframe || rec.timeframe || 'Trong tháng';
                    const actions = Array.isArray(rec.RecommendedActions) ? rec.RecommendedActions : (Array.isArray(rec.recommended_actions) ? rec.recommended_actions : []);

                    html += `
                        <div style="padding:12px;background:#f8fafc;border:1px solid var(--agent-border);border-radius:6px;">
                            <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:6px;flex-wrap:wrap;gap:6px;">
                                <div style="font-weight:700;font-size:0.85rem;color:var(--agent-text-main);">
                                    <span style="color:var(--agent-indigo);">#${idx + 1}.</span> ${escapeHtml(rec.Title || rec.title || 'Khuyến nghị')}
                                </div>
                                <div style="display:flex;gap:4px;flex-wrap:wrap;">
                                    <span style="font-size:0.7rem;background:#e0e7ff;color:#4338ca;padding:2px 8px;border-radius:12px;font-weight:600;"><i class="fas fa-building"></i> ${escapeHtml(dept)}</span>
                                    <span style="font-size:0.7rem;background:#ffffff;border:1px solid ${priColor};color:${priColor};padding:2px 8px;border-radius:12px;font-weight:600;">Ưu tiên ${escapeHtml(pri)}</span>
                                    <span style="font-size:0.7rem;background:#f1f5f9;color:var(--agent-text-muted);padding:2px 8px;border-radius:12px;">Hạn: ${escapeHtml(timef)}</span>
                                </div>
                            </div>
                            <div style="font-size:0.8rem;color:var(--agent-text-main);margin-bottom:4px;">
                                <strong>Quan sát:</strong> ${escapeHtml(rec.Observation || rec.observation || '--')}
                            </div>
                            <div style="font-size:0.8rem;color:var(--agent-text-secondary);margin-bottom:4px;">
                                <strong>Bằng chứng:</strong> <span style="color:var(--agent-indigo);">${escapeHtml(rec.Evidence || rec.evidence || '--')}</span>
                            </div>
                            ${(rec.PossibleImpact || rec.possible_impact) ? `<div style="font-size:0.8rem;color:var(--agent-text-secondary);margin-bottom:6px;"><strong>Tác động dự kiến:</strong> ${escapeHtml(rec.PossibleImpact || rec.possible_impact)}</div>` : ''}
                            ${actions.length > 0 ? `
                                <div style="margin-top:6px;padding-top:6px;border-top:1px dashed var(--agent-border);">
                                    <div style="font-size:0.75rem;font-weight:600;color:var(--agent-text-muted);margin-bottom:2px;">HÀNH ĐỘNG ĐỀ XUẤT:</div>
                                    <ul style="margin:0;padding-left:18px;font-size:0.78rem;color:var(--agent-text-main);">
                                        ${actions.map(act => `<li>${escapeHtml(act)}</li>`).join('')}
                                    </ul>
                                </div>
                            ` : ''}
                        </div>
                    `;
                });
                html += `</div>`;
            } else {
                html += `<div style="font-size:0.8rem;color:var(--agent-text-muted);">Chưa có khuyến nghị chiến lược nào được tạo.</div>`;
            }
            html += `</div>`;

            body.innerHTML = html;
        })
        .catch((err) => {
            console.error('Lỗi khi tải kết quả Social:', err);
            const badgeContainer = document.getElementById(`socialStatusBadgeContainer_${job.JobID}`);
            if (badgeContainer) {
                badgeContainer.innerHTML = '<span class="status-badge badge-failed"><i class="fas fa-triangle-exclamation"></i> Lỗi kết nối</span>';
            }
            const body = document.getElementById(`socialResultsBody_${job.JobID}`);
            if (body) {
                body.innerHTML = `
                    <div style="font-size:0.82rem;color:var(--agent-rose);background:#fee2e2;padding:10px 14px;border-radius:6px;">
                        <i class="fas fa-circle-exclamation"></i> Không thể tải kết quả phân tích mạng xã hội: ${escapeHtml(err.message || 'Lỗi mạng hoặc server không phản hồi.')}
                    </div>
                `;
            }
        });
}

function confirmAndPreviewJobMapping(jobId) {
    const sel = document.getElementById('jdConfirmDataTypeSelect');
    const val = sel ? sel.value : '';
    if (!val) {
        showToast('Vui lòng chọn loại dữ liệu nghiệp vụ trước khi xem ánh xạ.', 'warning');
        return;
    }
    triggerMapPreviewForJob(jobId, val);
}

function confirmAndValidateJob(jobId) {
    const sel = document.getElementById('jdConfirmDataTypeSelect');
    const val = sel ? sel.value : '';
    if (!val) {
        showToast('Vui lòng chọn loại dữ liệu nghiệp vụ trước khi kiểm tra dữ liệu.', 'warning');
        return;
    }
    triggerValidateJob(jobId, val);
}

function updatePipelineTimeline(jobOrStatus) {
    const steps = [
        document.getElementById('step-node-1'),
        document.getElementById('step-node-2'),
        document.getElementById('step-node-3'),
        document.getElementById('step-node-4'),
        document.getElementById('step-node-5'),
        document.getElementById('step-node-6')
    ];

    if (!steps[0]) return;

    const defaultLabels = [
        'Tiếp nhận & Nhận diện',
        'Ánh xạ dữ liệu',
        'Kiểm tra dữ liệu',
        'Thực thi quy trình',
        'Phê duyệt nghiệp vụ',
        'Kết nối hệ thống'
    ];

    // Reset classes and restore base label text
    steps.forEach((s, idx) => {
        if (s) {
            s.className = 'pipeline-step';
            const lbl = s.querySelector('.step-label');
            if (lbl) lbl.textContent = defaultLabels[idx];
        }
    });

    // Helper to set state and optional subtext for step i (0-based)
    function setStep(idx, state, subtext = '') {
        const el = steps[idx];
        if (!el) return;
        el.className = 'pipeline-step';
        if (state) el.classList.add(`step-${state}`);
        const lbl = el.querySelector('.step-label');
        if (lbl) {
            if (subtext) {
                lbl.innerHTML = `${defaultLabels[idx]}<br><small style="font-size:0.75rem;font-weight:600;display:inline-block;margin-top:2px;">${escapeHtml(subtext)}</small>`;
            } else {
                lbl.textContent = defaultLabels[idx];
            }
        }
    }

    // Normalize job object
    const job = (typeof jobOrStatus === 'object' && jobOrStatus !== null) ? jobOrStatus : { Status: String(jobOrStatus || '') };
    const status = String(job.Status || '').trim();
    const dataType = job.DetectedDataType || job.FinalDataType || '';
    const approvals = job.approval_requests || job.ApprovalRequests || [];
    const validRecords = (typeof job.ValidRecords === 'number') ? job.ValidRecords : 0;
    const totalRecords = (typeof job.TotalRecords === 'number') ? job.TotalRecords : 0;
    const hasExceptions = (typeof job.InvalidRecords === 'number' && job.InvalidRecords > 0);

    // Phân luồng đặc quyền cho Dữ liệu Mạng Xã Hội (SocialMediaDataset)
    const isSocialJob = Boolean(
        job.SocialDatasetID ||
        dataType === 'SocialMediaDataset' ||
        (job.ClassificationDetails && job.ClassificationDetails.detected_data_type === 'SocialMediaDataset')
    );

    if (isSocialJob) {
        setStep(0, 'completed', '(Nhận diện Social)');
        if (status === 'Completed' || job.SocialDatasetID) {
            setStep(1, 'completed', '(Tự động bóc tách)');
            setStep(2, 'completed', '(Phân tích AI)');
            setStep(3, 'completed', '(Đã ra quyết định)');
        } else {
            setStep(1, 'na', '(Bỏ qua ánh xạ)');
            setStep(2, 'na', '(Bỏ qua kiểm tra)');
            setStep(3, 'active', '(Chờ chạy 1-Click)');
        }
        setStep(4, 'na', '(Không áp dụng)');
        setStep(5, 'na', '(Không áp dụng)');
        return;
    }

    // Determine if approval applies to this job
    const requiresApproval = (dataType === 'SemesterGrade' || approvals.length > 0 || ['PendingApproval', 'PendingApprovalWithExceptions'].includes(status));

    // Evaluate approval outcomes if approvals exist
    const hasApproved = approvals.some(a => a.Status === 'Approved');
    const hasRejected = approvals.some(a => a.Status === 'Rejected');
    const hasPending = approvals.some(a => a.Status === 'Pending');
    const allApproved = approvals.length > 0 && approvals.every(a => a.Status === 'Approved');

    // Helper to evaluate approval step (index 4) and sync readiness (index 5)
    function evaluateApprovalAndSync(isCompletedWithExceptions = false) {
        if (!requiresApproval) {
            setStep(4, 'na', '(Không áp dụng)');
            setStep(5, isCompletedWithExceptions ? 'warning' : 'active', isCompletedWithExceptions ? '(Sẵn sàng đồng bộ có ngoại lệ)' : '(Sẵn sàng đồng bộ)');
            return;
        }

        // Bắt buộc phải có bằng chứng từ dữ liệu nghiệp vụ
        if (approvals.length === 0) {
            // Dữ liệu yêu cầu phê duyệt nhưng chưa phát sinh bản ghi phê duyệt nào
            setStep(4, 'warning', '(Chưa có bản ghi duyệt)');
            setStep(5, '', ''); // Bước 6 pending
            return;
        }

        if (hasPending) {
            // Còn ít nhất 1 yêu cầu đang chờ thẩm định
            if (hasApproved) {
                setStep(4, 'warning', '(Chờ duyệt - Duyệt 1 phần)');
            } else {
                setStep(4, isCompletedWithExceptions ? 'warning' : 'active', '(Đang chờ duyệt)');
            }
            setStep(5, '', ''); // Bước 6 pending, chưa thể đồng bộ
        } else if (hasRejected && !hasApproved) {
            // Bị từ chối hoàn toàn
            setStep(4, 'failed', '(Bị từ chối)');
            setStep(5, '', ''); // Bước 6 pending, không thể đồng bộ do từ chối
        } else if (allApproved) {
            // Toàn bộ các yêu cầu đã được phê duyệt
            setStep(4, 'completed', '(Đã duyệt)');
            setStep(5, isCompletedWithExceptions ? 'warning' : 'active', isCompletedWithExceptions ? '(Sẵn sàng đồng bộ có ngoại lệ)' : '(Sẵn sàng đồng bộ)');
        } else if (hasApproved && hasRejected) {
            // Có yêu cầu duyệt và có yêu cầu bị từ chối
            setStep(4, 'warning', '(Có yêu cầu bị từ chối)');
            setStep(5, 'warning', '(Đồng bộ có điều kiện)');
        } else {
            // Trạng thái khác (Cancelled / Chưa quyết định)
            setStep(4, 'warning', '(Chưa hoàn tất duyệt)');
            setStep(5, '', '');
        }
    }

    switch (status) {
        case 'Received':
            setStep(0, 'active', '(Đang tiếp nhận)');
            break;

        case 'NeedsConfirmation':
        case 'Unrecognized':
        case 'MixedDataDetected':
            setStep(0, 'warning', status === 'MixedDataDetected' ? '(Dữ liệu hỗn hợp)' : '(Cần xác nhận)');
            break;

        case 'Classified':
            setStep(0, 'completed');
            setStep(1, 'active', '(Chờ kiểm tra ánh xạ)');
            break;

        case 'Validated':
            setStep(0, 'completed');
            setStep(1, 'completed');
            setStep(2, 'completed', '(100% hợp lệ)');
            setStep(3, 'active', '(Sẵn sàng thực thi)');
            if (!requiresApproval) setStep(4, 'na', '(Không áp dụng)');
            break;

        case 'PartiallyValid':
        case 'ValidatedWithExceptions':
        case 'NeedsReview':
            setStep(0, 'completed');
            setStep(1, 'completed');
            setStep(2, 'warning', '(Có ngoại lệ / cảnh báo)');
            setStep(3, 'active', '(Sẵn sàng thực thi)');
            if (!requiresApproval) setStep(4, 'na', '(Không áp dụng)');
            break;

        case 'Executing':
            setStep(0, 'completed');
            setStep(1, 'completed');
            setStep(2, hasExceptions ? 'warning' : 'completed');
            setStep(3, 'active', '(Đang thực thi quy trình)');
            if (!requiresApproval) setStep(4, 'na', '(Không áp dụng)');
            break;

        case 'PendingApproval':
            setStep(0, 'completed');
            setStep(1, 'completed');
            setStep(2, 'completed');
            setStep(3, 'completed', '(Đã sinh bản ghi)');
            setStep(4, 'active', '(Đang chờ duyệt)');
            break;

        case 'PendingApprovalWithExceptions':
            setStep(0, 'completed');
            setStep(1, 'completed');
            setStep(2, 'warning', '(Có ngoại lệ)');
            setStep(3, 'completed', '(Đã sinh bản ghi)');
            setStep(4, 'warning', '(Chờ duyệt - có ngoại lệ)');
            break;

        case 'Completed':
            setStep(0, 'completed');
            setStep(1, 'completed', dataType === 'SocialMediaDataset' ? '(Tự động)' : '');
            setStep(2, 'completed', dataType === 'SocialMediaDataset' ? '(Tự động)' : '');
            setStep(3, 'completed', dataType === 'SocialMediaDataset' ? '(Đã phân tích & ra quyết định)' : '');
            if (dataType === 'SocialMediaDataset') {
                setStep(4, 'na', '(Không áp dụng)');
                setStep(5, 'na', '(Không áp dụng)');
            } else {
                evaluateApprovalAndSync(false);
            }
            break;

        case 'CompletedWithExceptions':
            setStep(0, 'completed');
            setStep(1, 'completed');
            setStep(2, 'warning', '(Có ngoại lệ)');
            setStep(3, 'completed', '(Thực thi có ngoại lệ)');
            evaluateApprovalAndSync(true);
            break;

        case 'CompletedNoNewRecords':
            setStep(0, 'completed');
            setStep(1, 'completed');
            setStep(2, 'completed');
            setStep(3, 'completed', '(Không có bản ghi mới)');
            setStep(4, 'na', '(Không áp dụng)');
            setStep(5, 'completed', '(Hoàn tất)');
            break;

        case 'ExecutionFailed':
            setStep(0, 'completed');
            setStep(1, 'completed');
            setStep(2, hasExceptions ? 'warning' : 'completed');
            setStep(3, 'failed', '(Lỗi thực thi quy trình)');
            if (!requiresApproval) setStep(4, 'na', '(Không áp dụng)');
            break;

        case 'Failed':
            // Phân định bước thất bại dựa trên dữ liệu thực tế
            if (validRecords > 0) {
                setStep(0, 'completed');
                setStep(1, 'completed');
                setStep(2, hasExceptions ? 'warning' : 'completed');
                setStep(3, 'failed', '(Lỗi thực thi)');
            } else if (totalRecords > 0) {
                setStep(0, 'completed');
                setStep(1, 'completed');
                setStep(2, 'failed', '(Lỗi kiểm tra dữ liệu)');
            } else if (dataType) {
                setStep(0, 'completed');
                setStep(1, 'failed', '(Lỗi ánh xạ dữ liệu)');
            } else {
                setStep(0, 'failed', '(Lỗi tiếp nhận)');
            }
            if (!requiresApproval) setStep(4, 'na', '(Không áp dụng)');
            break;

        default:
            // Trạng thái không xác định: TUYỆT ĐỐI không giả định thành công
            setStep(0, 'warning', `(${status || 'Không xác định'})`);
            break;
    }
}

function renderJobDetailFooterActions(job) {
    const footer = document.getElementById('jdModalFooterActions');
    footer.innerHTML = '<button type="button" class="btn-agent btn-agent-secondary" onclick="closeModal(\'jobDetailModal\')">Đóng</button>';

    const status = job.Status;

    // Fast-Track 1-Click cho Social Media (Hoàn toàn tách biệt khỏi luồng bảng biểu)
    const isSocialJob = Boolean(
        job.SocialDatasetID ||
        job.DetectedDataType === 'SocialMediaDataset' ||
        job.FinalDataType === 'SocialMediaDataset' ||
        (job.ClassificationDetails && job.ClassificationDetails.detected_data_type === 'SocialMediaDataset')
    );

    if (isSocialJob) {
        if (status === 'Completed' || job.SocialDatasetID) {
            const btnHub = document.createElement('button');
            btnHub.className = 'btn-agent btn-agent-primary';
            btnHub.style.cssText = 'background:linear-gradient(135deg, #4f46e5 0%, #06b6d4 100%);border:none;box-shadow:0 2px 6px rgba(79,70,229,0.3);font-weight:600;';
            btnHub.innerHTML = '<i class="fas fa-brain"></i> 💡 Mở Trung tâm Quyết định & Báo cáo';
            btnHub.onclick = () => {
                closeModal('jobDetailModal');
                if (job.SocialDatasetID) {
                    openDecisionSupportForDataset(job.SocialDatasetID);
                } else {
                    switchTab('decision-support');
                }
            };
            footer.appendChild(btnHub);
        } else {
            const btnAuto = document.createElement('button');
            btnAuto.className = 'btn-agent btn-agent-primary';
            btnAuto.id = `btnFooterAutoAnalyze_${job.JobID}`;
            btnAuto.style.cssText = 'background:linear-gradient(135deg, #4f46e5 0%, #06b6d4 100%);border:none;box-shadow:0 2px 6px rgba(79,70,229,0.3);font-weight:600;';
            btnAuto.innerHTML = '<i class="fas fa-magic"></i> ⚡ Phân tích & Ra Quyết định (1-Click)';
            btnAuto.onclick = () => triggerSocialAutoAnalyze(job.JobID);
            footer.appendChild(btnAuto);
        }
        return; // Dành riêng cho SocialMediaDataset: Dừng lại ở đây, không thêm các nút kiểm tra ánh xạ/gateway
    }

    // 1. Nút Xem trước ánh xạ Schema
    if (['Received', 'Classified', 'NeedsConfirmation', 'MixedDataDetected', 'Unrecognized'].includes(status)) {
        const btnMap = document.createElement('button');
        btnMap.className = 'btn-agent btn-agent-secondary';
        btnMap.innerHTML = '<i class="fas fa-table-columns"></i> Xem trước Ánh xạ';
        btnMap.onclick = () => {
            const sel = document.getElementById('jdConfirmDataTypeSelect');
            const chosen = sel ? sel.value : null;
            triggerMapPreviewForJob(job.JobID, chosen);
        };
        footer.appendChild(btnMap);
    }

    // 2. Nút Kiểm tra dữ liệu (Validate)
    if (['Classified', 'NeedsConfirmation'].includes(status)) {
        const btnVal = document.createElement('button');
        btnVal.className = 'btn-agent btn-agent-primary';
        btnVal.innerHTML = '<i class="fas fa-check-double"></i> Kiểm tra Dữ liệu';
        btnVal.onclick = () => {
            const sel = document.getElementById('jdConfirmDataTypeSelect');
            const chosen = sel ? sel.value : null;
            const selects = document.querySelectorAll('#jdMappingPreviewBox .jd-mapping-select');
            let mapping = null;
            if (selects && selects.length > 0) {
                mapping = {};
                selects.forEach(s => {
                    const srcCol = s.getAttribute('data-source-col');
                    const tgt = s.value;
                    if (srcCol && tgt) mapping[srcCol] = tgt;
                });
            }
            triggerValidateJob(job.JobID, chosen, mapping);
        };
        footer.appendChild(btnVal);
    }

    // 3. Nút Thực thi Quy trình (Execute)
    if (['Validated', 'PartiallyValid', 'ValidatedWithExceptions', 'NeedsReview'].includes(status)) {
        const btnExec = document.createElement('button');
        btnExec.className = 'btn-agent btn-agent-primary';
        btnExec.innerHTML = '<i class="fas fa-play"></i> Thực thi Quy trình';
        btnExec.onclick = () => confirmExecuteJob(job.JobID);
        footer.appendChild(btnExec);
    }

    // 4. Nút Xem Yêu cầu Phê duyệt (Chuyển sang tab Phê duyệt)
    const approvals = job.approval_requests || job.ApprovalRequests || [];
    if (['PendingApproval', 'PendingApprovalWithExceptions'].includes(status) || approvals.length > 0) {
        const btnAppr = document.createElement('button');
        btnAppr.className = 'btn-agent btn-agent-indigo';
        btnAppr.innerHTML = '<i class="fas fa-signature"></i> Xem Tab Phê duyệt';
        btnAppr.onclick = () => {
            closeModal('jobDetailModal');
            switchTab('approvals');
        };
        footer.appendChild(btnAppr);
    }

    // 5. Nút Xem Quyết định & Phân tích AI
    if (['Completed', 'CompletedWithExceptions', 'CompletedNoNewRecords', 'Validated', 'PartiallyValid'].includes(status)) {
        const btnDecision = document.createElement('button');
        btnDecision.className = 'btn-agent btn-agent-primary';
        btnDecision.style.background = 'linear-gradient(135deg, #4f46e5 0%, #06b6d4 100%)';
        btnDecision.innerHTML = '<i class="fas fa-brain"></i> Xem Quyết định & Phân tích AI';
        btnDecision.onclick = () => {
            closeModal('jobDetailModal');
            if (job.SocialDatasetID) {
                openDecisionSupportForDataset(job.SocialDatasetID);
            } else {
                switchTab('decision-support');
            }
        };
        footer.appendChild(btnDecision);
    }
}

async function triggerMapPreviewForJob(jobId, confirmedType = null) {
    try {
        const payload = {};
        if (confirmedType) payload.confirmed_data_type = confirmedType;

        const res = await fetch(getMapPreviewUrl(jobId), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        const data = await res.json();
        if (!res.ok || data.status !== 'success') {
            if (data.needs_confirmation) {
                showToast(data.message || 'Tệp dữ liệu cần xác nhận loại nghiệp vụ trước khi xem ánh xạ.', 'warning');
                openJobDetail(jobId);
                return;
            }
            showToast(data.message || 'Lỗi khi gọi API xem trước ánh xạ schema.', 'danger');
            return;
        }

        showToast('Đã tạo bản xem trước cấu hình ánh xạ dữ liệu thành công!', 'success');
        renderJobMappingPreview(jobId, data.data);

    } catch (err) {
        console.error('Lỗi xem trước mapping:', err);
        showToast('Lỗi khi gọi API xem trước ánh xạ schema.', 'danger');
    }
}

function renderJobMappingPreview(jobId, previewData) {
    let mapBox = document.getElementById('jdMappingPreviewBox');
    if (!mapBox) {
        mapBox = document.createElement('div');
        mapBox.id = 'jdMappingPreviewBox';
        const container = document.getElementById('jdStageDetailsContainer');
        container.appendChild(mapBox);
    }

    const mappings = previewData.column_mappings || [];
    const unmapped = previewData.unmapped_source_columns || [];
    const missing = previewData.missing_required_fields || [];
    const targetFieldsDef = previewData.available_target_fields || {};
    const targetFieldKeys = Object.keys(targetFieldsDef);

    let rowsHtml = '';
    mappings.forEach(m => {
        let optionsHtml = '<option value="">-- Bỏ qua (Không ánh xạ) --</option>';
        targetFieldKeys.forEach(fName => {
            const spec = targetFieldsDef[fName] || {};
            const isSel = (m.target_field === fName) ? 'selected' : '';
            const reqLabel = spec.required ? ' [Bắt buộc]' : '';
            const desc = spec.description ? ` - ${spec.description}` : '';
            optionsHtml += `<option value="${escapeHtml(fName)}" ${isSel}>${escapeHtml(fName)}${reqLabel}${desc ? ' (' + escapeHtml(desc) + ')' : ''}</option>`;
        });

        const isRequired = m.target_field && targetFieldsDef[m.target_field]?.required;
        const confText = m.target_field ? `${Math.round((m.confidence || 1) * 100)}%` : '--';

        rowsHtml += `
            <tr>
                <td style="vertical-align:middle;"><strong>${escapeHtml(m.source_column)}</strong></td>
                <td style="vertical-align:middle;">
                    <select class="agent-select jd-mapping-select" data-source-col="${escapeHtml(m.source_column)}" style="font-size:0.8rem;padding:4px 8px;border-radius:4px;width:100%;max-width:320px;">
                        ${optionsHtml}
                    </select>
                </td>
                <td style="vertical-align:middle;">${isRequired ? '<span class="status-badge" style="background:#fee2e2;color:#991b1b;">Bắt buộc</span>' : '<span class="status-badge" style="background:#f1f5f9;color:#64748b;">Tùy chọn</span>'}</td>
                <td style="vertical-align:middle;"><span style="font-weight:600;color:var(--agent-emerald);">${confText}</span></td>
                <td style="vertical-align:middle;font-size:0.78rem;color:var(--agent-text-secondary);">${escapeHtml(m.description || (m.target_field ? 'Khớp theo chuẩn nghiệp vụ' : 'Chưa ánh xạ'))}</td>
            </tr>
        `;
    });

    mapBox.style.cssText = 'padding:16px;background:#ffffff;border:1px solid var(--agent-teal);border-radius:var(--agent-radius-md);margin-bottom:16px;box-shadow:0 2px 8px rgba(13,148,136,0.1);';
    mapBox.innerHTML = `
        <div style="font-weight:700;color:var(--agent-teal);margin-bottom:12px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
            <div style="display:flex;align-items:center;gap:8px;">
                <i class="fas fa-table-columns"></i> Bước 2: Bảng Ánh xạ Dữ liệu (Schema Mapping)
            </div>
            <span class="status-badge" style="background:#ecfdf5;color:#065f46;">
                Nghiệp vụ: ${escapeHtml(previewData.effective_data_type || previewData.detected_data_type || '--')}
            </span>
        </div>

        <div style="font-size:0.83rem;color:var(--agent-text-secondary);margin-bottom:12px;">
            Hệ thống đã tự động gán các cột nguồn tốt nhất (Best-Match Ranking). Bạn có thể tùy chỉnh lại trường đích trước khi kiểm tra dữ liệu:
        </div>

        <div class="agent-table-wrap" style="max-height:300px;overflow-y:auto;border:1px solid var(--agent-border);border-radius:6px;margin-bottom:12px;">
            <table class="agent-table" style="font-size:0.82rem;margin-bottom:0;">
                <thead>
                    <tr>
                        <th style="min-width:140px;">Cột trong tệp tải lên</th>
                        <th style="min-width:260px;">Trường đích nghiệp vụ</th>
                        <th style="min-width:90px;">Tính chất</th>
                        <th style="min-width:80px;">Độ tin cậy</th>
                        <th style="min-width:160px;">Ghi chú</th>
                    </tr>
                </thead>
                <tbody>
                    ${rowsHtml || '<tr><td colspan="5" style="text-align:center;padding:16px;">Chưa có cột nào được ánh xạ.</td></tr>'}
                </tbody>
            </table>
        </div>

        ${missing.length > 0 ? `
            <div style="font-size:0.8rem;color:#b91c1c;background:#fee2e2;padding:8px 12px;border-radius:6px;margin-bottom:8px;">
                <i class="fas fa-triangle-exclamation"></i> <strong>Các trường bắt buộc còn thiếu:</strong> ${escapeHtml(missing.join(', '))}
            </div>
        ` : ''}

        ${unmapped.length > 0 ? `
            <div style="font-size:0.8rem;color:var(--agent-text-muted);background:#f8fafc;padding:8px 12px;border-radius:6px;margin-bottom:12px;">
                <i class="fas fa-info-circle"></i> <strong>Cột trong file không sử dụng:</strong> ${escapeHtml(unmapped.join(', '))}
            </div>
        ` : ''}

        <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:12px;padding-top:10px;border-top:1px dashed var(--agent-border);">
            <button class="btn-agent btn-agent-primary btn-agent-sm" onclick="submitJobMappingAndValidate(${jobId}, '${previewData.effective_data_type || ''}')">
                <i class="fas fa-check-double"></i> Chuyển sang Bước 3: Kiểm tra Dữ liệu
            </button>
        </div>
    `;

    mapBox.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function submitJobMappingAndValidate(jobId, confirmedType = null) {
    const selects = document.querySelectorAll('#jdMappingPreviewBox .jd-mapping-select');
    const mapping = {};
    const targetToSources = {};

    selects.forEach(sel => {
        const srcCol = sel.getAttribute('data-source-col');
        const tgtField = sel.value;
        if (srcCol && tgtField) {
            mapping[srcCol] = tgtField;
            if (!targetToSources[tgtField]) targetToSources[tgtField] = [];
            targetToSources[tgtField].push(srcCol);
        }
    });

    const conflicts = [];
    for (const [tgt, cols] of Object.entries(targetToSources)) {
        if (cols.length > 1) {
            conflicts.push(`Trường '${tgt}' đang được gán cho nhiều cột: [${cols.join(', ')}]`);
        }
    }
    if (conflicts.length > 0) {
        showToast('Xung đột ánh xạ: ' + conflicts[0], 'danger');
        return;
    }

    triggerValidateJob(jobId, confirmedType, mapping);
}

async function triggerValidateJob(jobId, confirmedType = null, customMapping = null) {
    try {
        const payload = {};
        if (confirmedType) payload.confirmed_data_type = confirmedType;
        if (customMapping && Object.keys(customMapping).length > 0) {
            payload.mapping = customMapping;
        }

        const res = await fetch(getValidateUrl(jobId), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        const data = await res.json();
        if (!res.ok || data.status !== 'success') {
            if (data.needs_confirmation) {
                showToast(data.message || 'Phiên xử lý yêu cầu xác nhận loại dữ liệu nghiệp vụ trước khi kiểm tra.', 'warning');
                openJobDetail(jobId);
                return;
            }
            showToast(data.message || 'Lỗi trong quá trình kiểm tra dữ liệu.', 'danger');
            return;
        }

        const validRecs = data.data?.valid_records || 0;
        const errRecs = data.data?.exception_records || 0;
        showToast(`Kiểm tra dữ liệu hoàn tất! (Hợp lệ: ${validRecs}, Cần xem xét/lỗi: ${errRecs})`, 'success');
        openJobDetail(jobId);
        loadDashboardStats();

    } catch (err) {
        console.error('Lỗi kiểm tra dữ liệu:', err);
        showToast('Lỗi khi gọi API xác thực dữ liệu.', 'danger');
    }
}

async function triggerSocialAutoAnalyze(jobId) {
    showToast(`Đang khởi chạy AI Agent phân tích tự động Job #${jobId}...`, 'info');
    const btns = [
        document.getElementById(`btnAutoAnalyze_${jobId}`),
        document.getElementById(`btnAutoAnalyzeClf_${jobId}`),
        document.getElementById(`btnFooterAutoAnalyze_${jobId}`)
    ];
    btns.forEach(b => {
        if (b) {
            b.disabled = true;
            b.innerHTML = '<i class="fas fa-spinner fa-spin"></i> AI Agent đang phân tích & sinh giải pháp...';
        }
    });

    try {
        const url = getSocialAutoAnalyzeUrl(jobId);
        const res = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });
        const data = await res.json();
        if (!res.ok || data.status !== 'success') {
            throw new Error(data.message || `Lỗi HTTP ${res.status}`);
        }

        showToast('AI Agent đã phân tích dữ liệu và sinh giải pháp hỗ trợ ra quyết định thành công!', 'success');
        loadDashboardStats();
        const resData = data.data || {};
        invalidateSocialDatasetsCache();
        if (resData.social_dataset_id) {
            openDecisionSupportForDataset(resData.social_dataset_id);
        } else {
            switchTab('decision-support');
            loadDecisionSupportTab(true);
        }
    } catch (err) {
        console.error('Lỗi phân tích tự động Social:', err);
        showToast(`Lỗi phân tích tự động: ${err.message}`, 'danger');
    } finally {
        btns.forEach(b => {
            if (b) {
                b.disabled = false;
                b.innerHTML = '<i class="fas fa-magic"></i> ⚡ Phân tích & Đưa ra Giải pháp (1-Click)';
            }
        });
    }
}

function confirmExecuteJob(jobId) {
    openConfirmModal(
        'Xác nhận Thực thi Quy trình Nghiệp vụ',
        `Bạn có chắc chắn muốn thực thi quy trình cho Phiên xử lý #${jobId}? Các bản ghi hợp lệ sẽ được chuyển vào cơ sở dữ liệu nhà trường. Đối với dữ liệu điểm thi hoặc tài vụ, hệ thống sẽ tự động tạo yêu cầu phê duyệt gửi tới Trưởng phòng ban.`,
        async () => {
            closeModal('confirmModal');
            try {
                const res = await fetch(getExecuteUrl(jobId), {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' }
                });
                const data = await res.json();
                if (!res.ok || data.status !== 'success') {
                    showToast(data.message || 'Lỗi trong quá trình thực thi quy trình.', 'danger');
                    return;
                }
                showToast(`Thực thi quy trình thành công! ${data.message || ''}`, 'success');
                openJobDetail(jobId);
                loadDashboardStats();
            } catch (err) {
                console.error('Lỗi thực thi:', err);
                showToast('Lỗi khi gọi API thực thi quy trình nghiệp vụ.', 'danger');
            }
        }
    );
}

function openSyncModalForJob(jobId) {
    document.getElementById('syncModalJobId').value = jobId;
    document.getElementById('syncModalActionName').value = '';
    const modal = document.getElementById('syncJobModal');
    modal.classList.add('open');

    // Nạp danh sách connector vào dropdown
    loadConnectorsForSyncDropdown();
}

async function loadConnectorsForSyncDropdown() {
    const select = document.getElementById('syncModalConnectorSelect');
    select.innerHTML = '<option value="">-- Đang nạp danh sách kết nối... --</option>';

    try {
        const res = await fetch(window.AGENT_CONFIG.endpoints.connectors);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        if (data.status === 'success' && data.data && data.data.connectors) {
            const list = data.data.connectors.filter(c => c.is_enabled);
            if (list.length === 0) {
                select.innerHTML = '<option value="">-- Không có Connector nào đang BẬT --</option>';
            } else {
                select.innerHTML = '<option value="">-- Chọn một cổng kết nối --</option>' +
                    list.map(c => `<option value="${c.connector_id}">[${c.connector_type}] ${escapeHtml(c.connector_name)} (Đích: ${escapeHtml(c.target_system)})</option>`).join('');
            }
        }
    } catch (err) {
        console.error('Lỗi nạp connectors:', err);
        select.innerHTML = '<option value="">-- Lỗi nạp danh sách Connector --</option>';
    }
}

async function executeSyncJobFromModal() {
    const jobId = document.getElementById('syncModalJobId').value;
    const connectorId = document.getElementById('syncModalConnectorSelect').value;
    const actionName = (document.getElementById('syncModalActionName').value || '').trim();

    if (!connectorId) {
        showToast('Vui lòng chọn một cổng kết nối trước khi đồng bộ.', 'warning');
        return;
    }

    const btn = document.getElementById('btnSubmitSyncJob');
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang đồng bộ...';

    try {
        const res = await fetch(getSyncJobUrl(jobId), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                connector_id: parseInt(connectorId),
                action_name: actionName || undefined
            })
        });

        const data = await res.json();
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-paper-plane"></i> Bắt đầu Đồng bộ';
        closeModal('syncJobModal');

        if (!res.ok || data.status !== 'success') {
            if (data.code === 'PREREQUISITE_NOT_MET') {
                showToast(`Điều kiện nghiệp vụ chưa đạt: ${data.message} (Yêu cầu phê duyệt bắt buộc trước khi gửi)`, 'danger');
            } else if (data.code === 'CONCURRENCY_CONFLICT') {
                showToast(`Xung đột đồng thời: Phiên đồng bộ đang được xử lý bởi tác vụ khác.`, 'warning');
            } else {
                showToast(data.message || 'Lỗi khi đồng bộ ra hệ thống ngoài.', 'danger');
            }
            return;
        }

        showToast('Đã thực hiện phiên đồng bộ ngoài thành công!', 'success');
        loadDashboardStats();
        switchTab('sync-logs');

    } catch (err) {
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-paper-plane"></i> Bắt đầu Đồng bộ';
        console.error('Lỗi đồng bộ:', err);
        showToast('Lỗi khi gọi API đồng bộ dữ liệu.', 'danger');
    }
}

/* --------------------------------------------------------------------------
   TAB 4: CỔNG KẾT NỐI (CONNECTORS GATEWAY)
   -------------------------------------------------------------------------- */
async function loadConnectors() {
    const container = document.getElementById('connectorsContainer');
    container.innerHTML = '<div class="col-12 text-center py-5 text-muted"><i class="fas fa-spinner fa-spin"></i> Đang nạp danh sách cấu hình kết nối...</div>';

    try {
        const res = await fetch(window.AGENT_CONFIG.endpoints.connectors);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        if (data.status === 'success' && data.data) {
            cachedConnectors = data.data.connectors || [];
            renderConnectorsList(cachedConnectors);
        }
    } catch (err) {
        console.error('Lỗi nạp connectors:', err);
        container.innerHTML = '<div class="col-12 text-center py-5 text-danger">Không thể nạp danh sách Connector từ máy chủ.</div>';
    }
}

function renderConnectorsList(connectors) {
    const container = document.getElementById('connectorsContainer');
    container.innerHTML = '';

    if (!connectors || connectors.length === 0) {
        container.innerHTML = '<div class="col-12 text-center py-5 text-muted">Chưa có cổng kết nối nào được cấu hình cho phòng ban của bạn.</div>';
        return;
    }

    // Phân loại cổng kết nối: Vận hành thực tế vs Thử nghiệm / Sandbox
    const isTestConn = (c) => {
        const text = `${c.connector_name || ''} ${c.connector_code || ''} ${c.target_system || ''}`.toLowerCase();
        return text.includes('test') || text.includes('receiver') || text.includes('flaky') || text.includes('mock');
    };

    const operational = connectors.filter(c => !isTestConn(c));
    const testGroup = connectors.filter(c => isTestConn(c));

    const renderCard = (c, isTest) => {
        const cardCol = document.createElement('div');
        cardCol.className = 'col-lg-6 mb-4';

        const secretBadge = c.has_secret_configured
            ? '<span class="status-badge" style="background:#dcfce7;color:#15803d;"><i class="fas fa-key"></i> Đã cấu hình</span>'
            : '<span class="status-badge" style="background:#fee2e2;color:#991b1b;"><i class="fas fa-triangle-exclamation"></i> Chưa cấu hình</span>';

        const typeBadge = `<span class="status-badge badge-classified">${escapeHtml(c.connector_type)}</span>`;
        const deptLabel = c.department_id ? `Phòng ban #${c.department_id}` : 'Dùng chung toàn trường';

        let purpose = 'Đồng bộ dữ liệu sang phần mềm chuyên trách của trường';
        if (c.connector_type === 'REST_API') purpose = 'Truyền nhận dữ liệu trực tiếp qua REST API';
        else if (c.connector_type === 'WEBHOOK') purpose = 'Bắn thông báo sự kiện theo thời gian thực (Webhook)';
        else if (c.connector_type === 'FILE_EXPORT') purpose = 'Xuất file dữ liệu chuẩn hóa để nhập thủ công vào hệ thống';

        const requiresSecret = Boolean(c.auth_type && c.auth_type !== 'None' && c.auth_type !== 'NoAuth');
        const hasSecret = Boolean(c.has_secret_configured);
        const isReady = !requiresSecret || hasSecret;

        const configBadge = isReady
            ? '<span class="status-badge" style="background:#dcfce7;color:#15803d;"><i class="fas fa-check-circle"></i> Sẵn sàng kết nối</span>'
            : '<span class="status-badge" style="background:#fee2e2;color:#991b1b;"><i class="fas fa-triangle-exclamation"></i> Chưa hoàn tất (Thiếu khóa bí mật)</span>';

        const canToggle = isReady;
        const toggleTip = !canToggle ? 'Không thể kích hoạt kết nối khi thiếu Khóa bí mật trong biến môi trường' : '';

        cardCol.innerHTML = `
            <div class="agent-card" style="margin-bottom:0;height:100%;display:flex;flex-direction:column;border:${isTest ? '1px dashed #f59e0b' : '1px solid var(--agent-border)'};">
                <div class="agent-card-header">
                    <div>
                        <div style="font-weight:700;font-size:1.05rem;color:var(--agent-text-main);">
                            ${escapeHtml(c.connector_name)}
                            ${isTest ? '<span class="status-badge" style="background:#fef3c7;color:#b45309;font-size:0.7rem;margin-left:6px;"><i class="fas fa-flask"></i> Cấu hình thử nghiệm</span>' : ''}
                        </div>
                        <div style="font-size:0.75rem;color:var(--agent-text-muted);">Mã: <code>${escapeHtml(c.connector_code)}</code> | ${deptLabel}</div>
                    </div>
                    <div style="display:flex;align-items:center;gap:8px;">
                        ${typeBadge}
                    </div>
                </div>
                <div class="agent-card-body" style="flex:1;">
                    <div style="font-size:0.85rem;margin-bottom:8px;">
                        <strong>Phần mềm đích:</strong> <span style="color:var(--agent-primary);font-weight:600;">${escapeHtml(c.target_system)}</span>
                    </div>
                    <div style="font-size:0.83rem;margin-bottom:8px;color:var(--agent-text-secondary);">
                        <strong>Mục đích kết nối:</strong> ${purpose}
                    </div>
                    <div style="font-size:0.83rem;margin-bottom:8px;">
                        <strong>Trạng thái cấu hình:</strong> ${configBadge}
                    </div>
                    <div style="font-size:0.83rem;margin-bottom:8px;">
                        <strong>Kiểm tra gần nhất:</strong> <span id="conn-test-status-${c.connector_id}" style="color:var(--agent-text-muted);font-size:0.8rem;"><i class="fas fa-circle-question"></i> Chưa kiểm tra</span>
                    </div>

                    <details style="margin-top:12px;border-top:1px dashed var(--agent-border);padding-top:8px;">
                        <summary style="cursor:pointer;font-size:0.8rem;color:var(--agent-primary);font-weight:600;"><i class="fas fa-sliders"></i> Cấu hình kỹ thuật nâng cao ${window.AGENT_CONFIG.isAdmin ? '(Admin)' : ''}</summary>
                        <div style="font-size:0.8rem;color:var(--agent-text-secondary);margin-top:8px;line-height:1.6;background:#f8fafc;padding:10px 12px;border-radius:6px;">
                            <div style="word-break:break-all;"><strong>Base URL:</strong> <code>${escapeHtml(c.base_url || 'N/A')}</code> <span style="font-size:0.72rem;color:var(--agent-text-muted);">(Địa chỉ dịch vụ nhận dữ liệu)</span></div>
                            <div style="margin-top:4px;"><strong>Phương thức xác thực:</strong> ${escapeHtml(c.auth_type || 'None')} <span style="font-size:0.72rem;color:var(--agent-text-muted);">(Cách chứng minh quyền kết nối)</span></div>
                            <div style="margin-top:4px;"><strong>Khóa bí mật:</strong> ${secretBadge} <span style="font-size:0.72rem;color:var(--agent-text-muted);">(Tham chiếu biến môi trường, tuyệt đối không lộ token thô)</span></div>
                            <div style="margin-top:4px;font-size:0.76rem;color:var(--agent-text-muted);">Timeout: ${c.timeout_seconds || 30}s | Thử lại tối đa: ${c.max_retries || 3} lần</div>
                        </div>
                    </details>
                </div>
                <div class="agent-card-footer" style="padding:14px 22px;background:#f8fafc;border-top:1px solid var(--agent-border);display:flex;justify-content:space-between;align-items:center;">
                    <div style="display:flex;align-items:center;gap:8px;">
                        <span style="font-size:0.82rem;font-weight:600;color:var(--agent-text-secondary);">Trạng thái:</span>
                        ${window.AGENT_CONFIG.isAdmin ? `
                            <label class="switch-label" title="${toggleTip}">
                                <input type="checkbox" ${c.is_enabled ? 'checked' : ''} ${!canToggle ? 'disabled' : ''} onchange="toggleConnectorSwitch(${c.connector_id}, this.checked)">
                                <span class="switch-slider ${!canToggle ? 'disabled' : ''}"></span>
                            </label>
                        ` : `
                            <span class="status-badge ${c.is_enabled ? 'badge-completed' : 'badge-failed'}">
                                ${c.is_enabled ? 'Đang Bật' : 'Đang Tắt'}
                            </span>
                        `}
                    </div>
                    <div style="display:flex;gap:6px;">
                        <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="testConnectorConnection(${c.connector_id})">
                            <i class="fas fa-plug"></i> Test kết nối
                        </button>
                        ${window.AGENT_CONFIG.isAdmin ? `
                            <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="openEditConnectorModal(${c.connector_id})">
                                <i class="fas fa-pen-to-square"></i> Sửa
                            </button>
                        ` : ''}
                    </div>
                </div>
            </div>
        `;
        return cardCol;
    };

    // 1. Hiển thị danh sách vận hành thực tế
    if (operational.length > 0) {
        const header = document.createElement('div');
        header.className = 'col-12 mb-3';
        header.innerHTML = '<h4 style="font-size:1.02rem;font-weight:700;color:var(--agent-text-main);margin:0;"><i class="fas fa-network-wired" style="color:var(--agent-primary);margin-right:8px;"></i> Cổng kết nối vận hành nghiệp vụ</h4><div style="font-size:0.8rem;color:var(--agent-text-muted);">Các cổng kết nối phục vụ chuyển giao dữ liệu sang phần mềm quản lý của trường.</div>';
        container.appendChild(header);

        operational.forEach(c => container.appendChild(renderCard(c, false)));
    }

    // 2. Hiển thị danh sách thử nghiệm (Controlled Test Receiver / Flaky / etc.)
    if (testGroup.length > 0) {
        const testHeader = document.createElement('div');
        testHeader.className = 'col-12 mt-3 mb-3';
        testHeader.innerHTML = '<div style="background:#fffbeb;border:1px solid #fde68a;border-radius:10px;padding:12px 16px;"><h4 style="font-size:0.95rem;font-weight:700;color:#92400e;margin:0;"><i class="fas fa-flask" style="margin-right:8px;"></i> Cấu hình thử nghiệm / Môi trường kiểm thử</h4><div style="font-size:0.8rem;color:#b45309;margin-top:2px;">Các cổng kết nối giả lập phục vụ kiểm thử tự động, không chuyển dữ liệu thực tế.</div></div>';
        container.appendChild(testHeader);

        testGroup.forEach(c => container.appendChild(renderCard(c, true)));
    }
}

async function toggleConnectorSwitch(connectorId, isEnabled) {
    const c = cachedConnectors.find(x => x.connector_id === connectorId);
    if (isEnabled && c && c.auth_type && c.auth_type !== 'None' && c.auth_type !== 'NoAuth' && !c.has_secret_configured) {
        showToast('Không thể kích hoạt kết nối: Phương thức xác thực yêu cầu Khóa bí mật nhưng chưa được cấu hình.', 'danger');
        loadConnectors();
        return;
    }

    try {
        const res = await fetch(getToggleConnectorUrl(connectorId), {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ is_enabled: isEnabled })
        });
        const data = await res.json();
        if (!res.ok || data.status !== 'success') {
            showToast(data.message || 'Lỗi khi thay đổi trạng thái kích hoạt của Connector.', 'danger');
            loadConnectors();
            return;
        }
        showToast(data.data.message || 'Cập nhật trạng thái thành công.', 'success');
        loadDashboardStats();
    } catch (err) {
        console.error('Lỗi toggle connector:', err);
        showToast('Lỗi máy chủ khi thay đổi trạng thái Connector.', 'danger');
        loadConnectors();
    }
}

async function testConnectorConnection(connectorId) {
    showToast('Đang gửi tín hiệu kiểm tra kết nối tới hệ thống đích...', 'info');
    const statusEl = document.getElementById(`conn-test-status-${connectorId}`);
    if (statusEl) statusEl.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang kiểm tra...';

    try {
        const res = await fetch(getTestConnectorUrl(connectorId), {
            method: 'POST'
        });
        const data = await res.json();
        if (!res.ok || data.status !== 'success') {
            showToast(`Kiểm tra kết nối thất bại: ${data.message}`, 'danger');
            if (statusEl) statusEl.innerHTML = '<span style="color:#ef4444;"><i class="fas fa-circle-xmark"></i> Thất bại</span>';
            return;
        }
        const testRes = data.data || {};
        if (testRes.success) {
            showToast(`Kiểm tra kết nối thành công! Phản hồi: ${testRes.status_code || 200} (${testRes.latency_ms || 0}ms)`, 'success');
            if (statusEl) statusEl.innerHTML = `<span style="color:#10b981;font-weight:600;"><i class="fas fa-circle-check"></i> Đạt (HTTP ${testRes.status_code || 200}, ${testRes.latency_ms || 0}ms)</span>`;
        } else {
            showToast(`Hệ thống đích phản hồi lỗi: ${testRes.error || 'N/A'}`, 'danger');
            if (statusEl) statusEl.innerHTML = `<span style="color:#ef4444;"><i class="fas fa-circle-xmark"></i> Lỗi: ${escapeHtml(testRes.error || 'N/A')}</span>`;
        }
    } catch (err) {
        console.error('Lỗi test kết nối:', err);
        showToast('Lỗi khi gửi yêu cầu kiểm tra kết nối.', 'danger');
        if (statusEl) statusEl.innerHTML = '<span style="color:#ef4444;"><i class="fas fa-triangle-exclamation"></i> Lỗi kết nối</span>';
    }
}

function openCreateConnectorModal() {
    document.getElementById('connectorModalTitle').innerText = 'Tạo mới Cổng kết nối Gateway';
    document.getElementById('connEditId').value = '';
    document.getElementById('connCode').value = '';
    document.getElementById('connName').value = '';
    document.getElementById('connType').value = 'REST_API';
    document.getElementById('connTarget').value = '';
    document.getElementById('connDept').value = '';
    document.getElementById('connBaseUrl').value = '';
    document.getElementById('connAuthType').value = 'BearerToken';
    document.getElementById('connSecretKey').value = '';
    document.getElementById('connTimeout').value = '30';
    document.getElementById('connMaxRetries').value = '3';

    document.getElementById('connectorModal').classList.add('open');
}

function openEditConnectorModal(connectorId) {
    const c = cachedConnectors.find(x => x.connector_id === connectorId);
    if (!c) return;

    document.getElementById('connectorModalTitle').innerText = `Chỉnh sửa Cổng kết nối #${connectorId}`;
    document.getElementById('connEditId').value = connectorId;
    document.getElementById('connCode').value = c.connector_code || '';
    document.getElementById('connName').value = c.connector_name || '';
    document.getElementById('connType').value = c.connector_type || 'REST_API';
    document.getElementById('connTarget').value = c.target_system || '';
    document.getElementById('connDept').value = c.department_id || '';
    document.getElementById('connBaseUrl').value = c.base_url || '';
    document.getElementById('connAuthType').value = c.auth_type || 'None';
    document.getElementById('connSecretKey').value = c.SecretReferenceKey || '';
    document.getElementById('connTimeout').value = c.timeout_seconds || 30;
    document.getElementById('connMaxRetries').value = c.max_retries || 3;

    document.getElementById('connectorModal').classList.add('open');
}

async function saveConnectorConfig() {
    const editId = document.getElementById('connEditId').value;
    const code = document.getElementById('connCode').value.trim();
    const name = document.getElementById('connName').value.trim();
    const cType = document.getElementById('connType').value;
    const target = document.getElementById('connTarget').value.trim();
    const deptId = document.getElementById('connDept').value;
    const baseUrl = document.getElementById('connBaseUrl').value.trim();
    const authType = document.getElementById('connAuthType').value;
    const secretKey = document.getElementById('connSecretKey').value.trim();
    const timeout = parseInt(document.getElementById('connTimeout').value) || 30;
    const retries = parseInt(document.getElementById('connMaxRetries').value) || 3;

    if (!code || !name || !target) {
        showToast('Vui lòng điền đầy đủ các trường bắt buộc (*).', 'warning');
        return;
    }

    const payload = {
        connector_code: code,
        connector_name: name,
        connector_type: cType,
        target_system: target,
        department_id: deptId ? parseInt(deptId) : null,
        base_url: baseUrl,
        auth_type: authType,
        secret_reference_key: secretKey,
        timeout_seconds: timeout,
        max_retries: retries
    };

    const isEdit = Boolean(editId);
    const url = isEdit ? getConnectorDetailUrl(editId) : window.AGENT_CONFIG.endpoints.connectors;
    const method = isEdit ? 'PUT' : 'POST';

    try {
        const res = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (!res.ok || data.status !== 'success') {
            showToast(data.message || 'Lỗi khi lưu cấu hình Connector.', 'danger');
            return;
        }

        showToast(data.message || 'Đã lưu cấu hình Connector thành công!', 'success');
        closeModal('connectorModal');
        loadConnectors();
    } catch (err) {
        console.error('Lỗi lưu connector:', err);
        showToast('Lỗi khi gọi API lưu cấu hình Connector.', 'danger');
    }
}

/* --------------------------------------------------------------------------
   TAB 5: GIÁM SÁT ĐỒNG BỘ NGOÀI (EXTERNAL SYNC LOGS & RETRY)
   -------------------------------------------------------------------------- */
function changeSyncPage(delta) {
    loadSyncLogs(currentSyncPage + delta);
}

async function loadSyncLogs(page = 1) {
    currentSyncPage = page;
    const limit = 15;
    const status = document.getElementById('syncFilterStatus').value;
    const deptId = document.getElementById('syncFilterDepartment').value;

    let url = `${window.AGENT_CONFIG.endpoints.syncLogs}?page=${page}&limit=${limit}`;
    if (status) url += `&status=${encodeURIComponent(status)}`;
    if (deptId) url += `&department_id=${encodeURIComponent(deptId)}`;

    const tbody = document.getElementById('syncLogsTableBody');
    tbody.innerHTML = '<tr><td colspan="9" style="text-align:center;padding:30px;color:var(--agent-text-muted);"><i class="fas fa-spinner fa-spin"></i> Đang tải nhật ký đồng bộ...</td></tr>';

    try {
        const res = await fetch(url);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        if (data.status === 'success' && data.data) {
            renderSyncLogsTable(data.data.items || [], data.data.total || 0, page, limit);
        }
    } catch (err) {
        console.error('Lỗi tải sync logs:', err);
        tbody.innerHTML = '<tr><td colspan="9" style="text-align:center;padding:30px;color:var(--agent-rose);">Không thể lấy nhật ký đồng bộ từ máy chủ.</td></tr>';
    }
}

function renderSyncLogsTable(items, total, page, limit) {
    const tbody = document.getElementById('syncLogsTableBody');
    tbody.innerHTML = '';

    if (!items || items.length === 0) {
        tbody.innerHTML = '<tr><td colspan="9" style="text-align:center;padding:30px;color:var(--agent-text-muted);">Không có nhật ký đồng bộ nào phù hợp với bộ lọc.</td></tr>';
        document.getElementById('syncPaginationInfo').innerText = 'Hiển thị 0 kết quả';
        document.getElementById('btnSyncPrevPage').disabled = true;
        document.getElementById('btnSyncNextPage').disabled = true;
        return;
    }

    items.forEach(s => {
        const tr = document.createElement('tr');
        const canRetry = (s.Status === 'Failed' || s.Status === 'UnknownOutcome');

        tr.innerHTML = `
            <td><strong>#${s.SyncLogID}</strong></td>
            <td><a href="#" onclick="openJobDetail(${s.JobID}); return false;">#${s.JobID}</a></td>
            <td>
                <strong>${escapeHtml(s.ConnectorName || s.ConnectorCode || '--')}</strong>
                <div style="font-size:0.75rem;color:var(--agent-text-muted);">${escapeHtml(s.ConnectorType || '')}</div>
            </td>
            <td>${escapeHtml(s.TargetSystem || '--')}</td>
            <td>${formatSyncStatusBadge(s.Status)}</td>
            <td>
                <div style="font-size:0.75rem;max-width:140px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
                    <code>${escapeHtml(s.IdempotencyKey || '--')}</code>
                </div>
            </td>
            <td style="font-size:0.78rem;color:var(--agent-text-muted);">${s.SyncedAt || '--'}</td>
            <td>
                <div style="max-width:200px;font-size:0.8rem;color:${s.Status === 'Failed' ? 'var(--agent-rose)' : 'var(--agent-text-secondary)'};word-break:break-all;">
                    ${escapeHtml(s.ErrorMessage || 'Thành công (Remote ID: ' + (s.RemoteRecordID || 'ACK') + ')')}
                </div>
            </td>
            <td>
                ${canRetry ? `
                    <button class="btn-agent btn-agent-amber btn-agent-sm" onclick="openRetrySyncModal(${s.SyncLogID}, '${s.Status}')">
                        <i class="fas fa-rotate-right"></i> Thử lại
                    </button>
                ` : `
                    <span style="font-size:0.75rem;color:var(--agent-text-muted);">-</span>
                `}
            </td>
        `;
        tbody.appendChild(tr);
    });

    const totalPages = Math.ceil(total / limit) || 1;
    document.getElementById('syncPaginationInfo').innerText = `Trang ${page} / ${totalPages} (Tổng cộng ${total} lượt)`;
    document.getElementById('btnSyncPrevPage').disabled = (page <= 1);
    document.getElementById('btnSyncNextPage').disabled = (page >= totalPages);
}

let pendingRetrySyncId = null;
let pendingRetryStatus = null;

function openRetrySyncModal(syncId, status) {
    pendingRetrySyncId = syncId;
    pendingRetryStatus = status;

    document.getElementById('retrySyncIdLabel').innerText = `#${syncId}`;
    const warnBox = document.getElementById('retrySyncWarningBox');
    const chkWrap = document.getElementById('retryUnknownCheckboxWrap');
    const chk = document.getElementById('chkConfirmUnknownSafety');
    if (chk) chk.checked = false;

    if (status === 'UnknownOutcome') {
        warnBox.style.display = 'flex';
        chkWrap.style.display = 'block';
    } else {
        warnBox.style.display = 'none';
        chkWrap.style.display = 'none';
    }

    document.getElementById('retrySyncModal').classList.add('open');
}

async function executeRetrySync() {
    if (!pendingRetrySyncId) return;

    if (pendingRetryStatus === 'UnknownOutcome') {
        const chk = document.getElementById('chkConfirmUnknownSafety');
        if (!chk || !chk.checked) {
            showToast('Bạn phải đánh dấu xác nhận đã đối soát an toàn trước khi thử lại UnknownOutcome.', 'warning');
            return;
        }
    }

    const btn = document.getElementById('btnSubmitRetrySync');
    btn.disabled = true;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang thử lại...';

    try {
        const res = await fetch(getRetrySyncUrl(pendingRetrySyncId), {
            method: 'POST'
        });
        const data = await res.json();
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-arrow-rotate-right"></i> Tiến hành Thử lại';
        closeModal('retrySyncModal');

        if (!res.ok || data.status !== 'success') {
            showToast(data.message || 'Lỗi khi thử lại phiên đồng bộ.', 'danger');
            return;
        }

        showToast(data.message || 'Đã thực hiện thử lại đồng bộ thành công!', 'success');
        loadSyncLogs(currentSyncPage);
        loadDashboardStats();
    } catch (err) {
        btn.disabled = false;
        btn.innerHTML = '<i class="fas fa-arrow-rotate-right"></i> Tiến hành Thử lại';
        console.error('Lỗi retry sync:', err);
        showToast('Lỗi khi gọi API thử lại đồng bộ.', 'danger');
    }
}

/* --------------------------------------------------------------------------
   SHARED CACHE: TẬP DỮ LIỆU MẠNG XÃ HỘI (TRÁNH GỌI LẶP KHI CHUYỂN TAB)
   -------------------------------------------------------------------------- */
let sharedSocialDatasets = [];
let sharedSocialDatasetsFetchedAt = 0;
let sharedSocialDatasetsInFlight = null;

function invalidateSocialDatasetsCache() {
    sharedSocialDatasets = [];
    sharedSocialDatasetsFetchedAt = 0;
    sharedSocialDatasetsInFlight = null;
    allDecisionDatasets = [];
    if (typeof decisionSupportCache !== 'undefined') {
        decisionSupportCache = {};
    }
    if (typeof lastDecisionRenderSignature !== 'undefined') {
        lastDecisionRenderSignature = {};
    }
}

async function getSocialDatasetsCached(forceRefresh = false) {
    if (forceRefresh) {
        sharedSocialDatasets = [];
        sharedSocialDatasetsFetchedAt = 0;
        sharedSocialDatasetsInFlight = null;
    }
    const now = Date.now();
    if (!forceRefresh && sharedSocialDatasets.length > 0 && (now - sharedSocialDatasetsFetchedAt) < 15000) {
        return sharedSocialDatasets;
    }
    if (!forceRefresh && sharedSocialDatasetsInFlight) {
        return sharedSocialDatasetsInFlight;
    }
    sharedSocialDatasetsInFlight = (async () => {
        const res = await fetch('/api/v1/social/datasets');
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        sharedSocialDatasets = data.datasets || [];
        sharedSocialDatasetsFetchedAt = Date.now();
        return sharedSocialDatasets;
    })();
    try {
        return await sharedSocialDatasetsInFlight;
    } finally {
        sharedSocialDatasetsInFlight = null;
    }
}

/* --------------------------------------------------------------------------
   TAB 6: KIỂM DUYỆT HÀNH ĐỘNG ĐỐI NGOẠI AI (HUMAN-IN-THE-LOOP APPROVALS)
   -------------------------------------------------------------------------- */
let allApprovalDatasets = [];
let pendingApprovalDatasetPreselect = null;
let hasRenderedApprovalsOnce = false;
let lastApprovalsRenderSignature = null;

function goToApprovalsForCurrentDataset() {
    pendingApprovalDatasetPreselect = (typeof currentDecisionDatasetId !== 'undefined' && currentDecisionDatasetId)
        ? String(currentDecisionDatasetId)
        : '';
    switchTab('approvals');
}

function updateApprovalDatasetMetaBadge(datasetId) {
    const metaContainer = document.getElementById('approvalDatasetMetaBadge');
    if (!metaContainer) return;
    if (!datasetId) {
        metaContainer.innerHTML = `
            <span class="status-badge" style="background:#ede9fe;color:#6d28d9;font-weight:600;">
                <i class="fas fa-layer-group"></i> Hiển thị tổng hợp toàn bộ tập dữ liệu
            </span>
        `;
    } else {
        const ds = allApprovalDatasets.find(d => String(d.DatasetID) === String(datasetId));
        const posts = ds ? (ds.TotalPosts || 0) : 0;
        const cmts = ds ? (ds.TotalComments || 0) : 0;
        metaContainer.innerHTML = `
            <span class="status-badge" style="background:#e0e7ff;color:#3730a3;font-weight:700;">
                <i class="fas fa-filter"></i> Lọc riêng: Tập dữ liệu #${escapeHtml(datasetId)}
            </span>
            <span class="status-badge" style="background:#f1f5f9;color:#475569;font-size:0.75rem;">
                ${posts} bài viết • ${cmts} bình luận
            </span>
        `;
    }
}

async function populateApprovalDatasetsDropdown(preselectId = null, forceRefresh = false) {
    const selector = document.getElementById('approvalDatasetSelector');
    if (!selector) return;

    try {
        allApprovalDatasets = await getSocialDatasetsCached(forceRefresh);

        const currentVal = (preselectId !== null && preselectId !== undefined) ? String(preselectId) : selector.value;
        let html = '<option value="">-- Tất cả tập dữ liệu mạng xã hội --</option>';
        allApprovalDatasets.forEach(ds => {
            const countInfo = `(${ds.TotalPosts || 0} bài viết, ${ds.TotalComments || 0} bình luận)`;
            const statusStr = ds.AnalysisStatus ? ` - [${ds.AnalysisStatus}]` : '';
            const selected = (String(currentVal) === String(ds.DatasetID)) ? 'selected' : '';
            html += `<option value="${ds.DatasetID}" ${selected}>#${ds.DatasetID} - ${escapeHtml(ds.DatasetName)} ${countInfo}${statusStr}</option>`;
        });
        selector.innerHTML = html;
        if (currentVal !== undefined && currentVal !== null) {
            selector.value = currentVal;
        }
    } catch (err) {
        console.error('Lỗi nạp datasets cho approvals:', err);
    }
}

function onApprovalDatasetChanged(datasetId) {
    updateApprovalDatasetMetaBadge(datasetId);
    loadApprovals(1);
}

async function loadApprovals(page = 1, opts = {}) {
    const statusEl = document.getElementById('approvalFilterStatus');
    const status = statusEl ? statusEl.value : '';
    const selectorEl = document.getElementById('approvalDatasetSelector');
    const datasetId = (opts && opts.overrideDatasetId !== undefined)
        ? opts.overrideDatasetId
        : (selectorEl ? selectorEl.value : '');

    let url = `${window.AGENT_CONFIG.endpoints.approvals}?page=${page}&limit=20`;
    if (status) url += `&status=${encodeURIComponent(status)}`;
    if (datasetId) url += `&dataset_id=${encodeURIComponent(datasetId)}`;

    const tbody = document.getElementById('approvalsTableBody');
    if (!tbody) return;

    // Chỉ hiện spinner xoay ở lần tải đầu tiên hoặc khi buộc làm mới, tránh chớp xoay khi chuyển tab qua lại
    const shouldShowSpinner = !(opts && opts.silent && hasRenderedApprovalsOnce);
    if (shouldShowSpinner) {
        tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:30px;color:var(--agent-text-muted);"><i class="fas fa-spinner fa-spin"></i> Đang tải yêu cầu kiểm duyệt AI...</td></tr>';
    }

    try {
        const res = await fetch(url);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        if (data.status === 'success' && data.data) {
            const items = data.data.items || [];
            const sig = JSON.stringify(items);
            if (!shouldShowSpinner && hasRenderedApprovalsOnce && sig === lastApprovalsRenderSignature) {
                return;
            }
            lastApprovalsRenderSignature = sig;
            renderApprovalsTable(items);
            hasRenderedApprovalsOnce = true;
        }
    } catch (err) {
        console.error('Lỗi tải approvals:', err);
        if (shouldShowSpinner) {
            tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:30px;color:var(--agent-rose);">Không thể lấy danh sách phê duyệt từ máy chủ.</td></tr>';
        }
    }
}

let currentApprovalsMap = {};

function renderApprovalsTable(items) {
    const tbody = document.getElementById('approvalsTableBody');
    tbody.innerHTML = '';
    currentApprovalsMap = {};

    if (!items || items.length === 0) {
        tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:36px;color:var(--agent-text-muted);"><i class="fas fa-shield-halved fa-2x" style="color:#c4b5fd;margin-bottom:8px;display:block;"></i>Hiện chưa có lệnh điều phối nào gửi sang kiểm duyệt (Hãy vào Tab Quyết định & Giải pháp bấm Phát lệnh điều phối để tạo phiếu thật từ dữ liệu).</td></tr>';
        return;
    }

    items.forEach(a => {
        currentApprovalsMap[a.ApprovalID] = a;
        const tr = document.createElement('tr');
        const isPending = (a.Status === 'Pending');
        const isRejected = (a.Status === 'Rejected');
        const details = a.ActionDetailsJSON || {};

        const actionType = a.ActionType || '';
        let actionBadge = '';
        const isDispatchApproval = (actionType === 'DispatchExecutionApproval');
        const isSocialReplyPublish = (actionType === 'SocialReplyPublishApproval');
        const isCrisisStatement = (actionType === 'CrisisStatementApproval' || actionType === 'CrisisDispatchApproval');
        if (isDispatchApproval) {
            actionBadge = `<span class="status-badge" style="background:#e0e7ff;color:#3730a3;font-size:0.75rem;font-weight:700;"><i class="fas fa-paper-plane"></i> Lệnh Điều Phối QĐ</span>`;
        } else if (isSocialReplyPublish) {
            actionBadge = `<span class="status-badge" style="background:#d1fae5;color:#065f46;font-size:0.75rem;font-weight:700;"><i class="fas fa-share-from-square"></i> Trả Lời Trực Tiếp MXH</span>`;
        } else if (actionType === 'SocialResponseApproval') {
            actionBadge = `<span class="status-badge" style="background:#ede9fe;color:#5b21b6;font-size:0.75rem;font-weight:700;"><i class="fas fa-comment-dots"></i> Phát Ngôn Đối Ngoại</span>`;
        } else if (isCrisisStatement) {
            actionBadge = `<span class="status-badge" style="background:#fee2e2;color:#991b1b;font-size:0.75rem;font-weight:700;"><i class="fas fa-bullhorn"></i> Thông Cáo Khẩn (MXH)</span>`;
        } else {
            actionBadge = `<span class="status-badge" style="background:#f1f5f9;color:#475569;font-size:0.75rem;font-weight:700;">${escapeHtml(actionType || '--')}</span>`;
        }

        const ticketCode = details.ticket_code || '';
        const socialSnippet = details.social_snippet || a.Reason || 'Phản ánh mạng xã hội';
        const sourcePlatform = details.source_platform || 'Mạng xã hội';
        const priority = details.priority || 'Medium';
        const priColor = (priority === 'High') ? '#b91c1c' : ((priority === 'Low') ? '#047857' : '#b45309');
        const priBg = (priority === 'High') ? '#fef2f2' : ((priority === 'Low') ? '#f0fdf4' : '#fffbeb');

        const proposedText = details.proposed_action || details.proposed_response || a.Reason || '';
        const deptName = a.DepartmentName || details.target_department || 'Chung';

        tr.innerHTML = `
            <td>
                <strong style="color:#4f46e5;">#${a.ApprovalID}</strong>
                ${ticketCode ? `<div style="font-size:0.7rem;color:#3730a3;font-weight:700;margin-top:2px;">${escapeHtml(ticketCode)}</div>` : ''}
            </td>
            <td>
                <div>${actionBadge}</div>
                <div style="font-size:0.72rem;color:var(--agent-text-muted);margin-top:3px;">
                    Nguồn: <strong>${escapeHtml(sourcePlatform)}</strong>${details.dataset_id ? ` • Tập #${details.dataset_id}` : ''}
                </div>
            </td>
            <td>
                <div style="font-weight:600;color:var(--agent-text-main);font-size:0.82rem;">
                    <i class="fas fa-building" style="color:#6366f1;font-size:0.75rem;"></i> ${escapeHtml(deptName)}
                </div>
                ${details.recipient ? `<div style="font-size:0.72rem;color:#475569;">Đầu mối: ${escapeHtml(details.recipient)}</div>` : ''}
                <div style="margin-top:3px;">
                    <span style="font-size:0.7rem;background:${priBg};color:${priColor};padding:2px 8px;border-radius:10px;font-weight:700;">
                        Ưu tiên: ${escapeHtml(priority)}
                    </span>
                </div>
            </td>
            <td>
                <div style="font-size:0.8rem;color:var(--agent-text-main);line-height:1.45;background:#f8fafc;padding:6px 10px;border-radius:6px;border-left:3px solid #64748b;">
                    <em>"${escapeHtml(socialSnippet.length > 110 ? socialSnippet.substring(0, 110) + '...' : socialSnippet)}"</em>
                </div>
            </td>
            <td>
                <div style="font-size:0.8rem;color:#2e1065;background:#f5f3ff;border:1px solid #ddd6fe;border-left:3px solid #7c3aed;padding:8px 10px;border-radius:6px;line-height:1.45;">
                    <div style="font-size:0.7rem;font-weight:700;color:#6d28d9;text-transform:uppercase;margin-bottom:2px;">
                        <i class="fas fa-robot"></i> ${isDispatchApproval ? 'Kế hoạch & Lệnh điều phối:' : (isCrisisStatement ? 'Dự thảo thông cáo công khai:' : 'Dự thảo phát ngôn công khai:')}
                    </div>
                    ${escapeHtml(proposedText.length > 130 ? proposedText.substring(0, 130) + '...' : proposedText)}
                </div>
            </td>
            <td>${formatApprovalStatusBadge(a.Status)}</td>
            <td style="font-size:0.75rem;color:var(--agent-text-muted);">${a.RequestedAt ? a.RequestedAt.substring(0, 16) : '--'}</td>
            <td style="text-align:center;">
                ${isPending ? `
                    <div style="display:flex;gap:6px;justify-content:center;">
                        <button class="btn-agent btn-agent-sm" onclick="openApproveModal(${a.ApprovalID})" style="background:#059669;color:#fff;border:none;padding:5px 10px;font-weight:600;box-shadow:0 1px 4px rgba(5,150,105,0.25);" title="Thẩm định & Phê duyệt kích hoạt thực thi">
                            <i class="fas fa-check"></i> Duyệt
                        </button>
                        <button class="btn-agent btn-agent-danger btn-agent-sm" onclick="openRejectModal(${a.ApprovalID})" style="padding:5px 10px;font-weight:600;" title="Từ chối & Trả lại điều chỉnh">
                            <i class="fas fa-xmark"></i> Từ chối
                        </button>
                    </div>
                ` : (isRejected ? `
                    <div style="font-size:0.74rem;color:#b91c1c;font-weight:600;" title="${escapeHtml(a.Comments || '')}">
                        <i class="fas fa-ban"></i> Đã từ chối
                    </div>
                ` : (isSocialReplyPublish && details.publish_id ? `
                    <div style="display:flex;flex-direction:column;gap:4px;align-items:center;">
                        <button class="btn-agent btn-agent-sm" onclick="executeSocialReplyPublish(${Number(details.publish_id)}, this)" style="background:linear-gradient(135deg,#059669,#0d9488);color:#fff;border:none;padding:5px 10px;font-weight:700;font-size:0.74rem;" title="Thực thi đăng câu trả lời trực tiếp lên ${escapeHtml(sourcePlatform)}">
                            <i class="fas fa-rocket"></i> Đăng lên ${escapeHtml(sourcePlatform)}
                        </button>
                    </div>
                ` : `
                    <div style="font-size:0.74rem;color:#047857;font-weight:600;">
                        <i class="fas fa-circle-check"></i> ${a.ApprovedBy ? 'Đã kích hoạt' : 'Đã xử lý'}
                    </div>
                `))}
            </td>
        `;
        tbody.appendChild(tr);
    });
}

function openApproveModal(apprId) {
    document.getElementById('apprTargetId').value = apprId;
    document.getElementById('apprModalTitleLabel').innerText = `#${apprId}`;
    document.getElementById('apprComments').value = '';

    const req = currentApprovalsMap[apprId];
    const previewBox = document.getElementById('apprDraftPreviewBox');
    const previewText = document.getElementById('apprDraftPreviewText');
    if (req && req.ActionDetailsJSON && (req.ActionDetailsJSON.proposed_response || req.ActionDetailsJSON.proposed_action)) {
        const text = req.ActionDetailsJSON.proposed_response || req.ActionDetailsJSON.proposed_action;
        if (previewBox && previewText) {
            previewText.innerText = text;
            previewBox.style.display = 'block';
        }
    } else {
        if (previewBox) previewBox.style.display = 'none';
    }

    document.getElementById('approveModal').classList.add('open');
}

function openRejectModal(apprId) {
    document.getElementById('rejectTargetId').value = apprId;
    document.getElementById('rejectModalTitleLabel').innerText = `#${apprId}`;
    document.getElementById('rejectReason').value = '';
    document.getElementById('rejectModal').classList.add('open');
}

async function submitApprovalDecision(isApprove) {
    const apprId = isApprove ? document.getElementById('apprTargetId').value : document.getElementById('rejectTargetId').value;
    const url = isApprove ? getApproveUrl(apprId) : getRejectUrl(apprId);

    const payload = {};
    if (isApprove) {
        payload.comments = document.getElementById('apprComments').value.trim() || undefined;
    } else {
        const reason = document.getElementById('rejectReason').value.trim();
        if (!reason) {
            showToast('Vui lòng nêu rõ lý do từ chối phê duyệt.', 'warning');
            return;
        }
        payload.reason = reason;
    }

    try {
        const res = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await res.json();

        if (isApprove) closeModal('approveModal');
        else closeModal('rejectModal');

        if (!res.ok || data.status !== 'success') {
            showToast(data.message || 'Lỗi khi gửi quyết định phê duyệt.', 'danger');
            return;
        }

        const successMsg = (data.data && data.data.message)
            ? data.data.message
            : (isApprove ? 'Đã phê duyệt & kích hoạt lệnh điều phối!' : 'Đã từ chối yêu cầu phê duyệt!');
        showToast(successMsg, isApprove ? 'success' : 'warning');
        loadApprovals(1, { silent: true });
        loadDashboardStats();
        if (currentDecisionDatasetId) {
            loadDecisionSupportForDataset(currentDecisionDatasetId, { forceRefresh: true, silent: true });
        }

        // Tự động làm mới modal chi tiết Job nếu đang mở
        if (currentDetailJobId) {
            const jm = document.getElementById('jobDetailModal');
            if (jm && jm.classList.contains('open')) {
                openJobDetail(currentDetailJobId);
            }
        }
    } catch (err) {
        console.error('Lỗi phê duyệt:', err);
        showToast('Lỗi khi gửi quyết định phê duyệt tới máy chủ.', 'danger');
    }
}

/* --------------------------------------------------------------------------
   TAB 7: NHẬT KÝ KIỂM TOÁN (AUDIT LOGS - ADMIN ONLY)
   -------------------------------------------------------------------------- */
function changeAuditPage(delta) {
    loadAuditLogs(currentAuditPage + delta);
}

async function loadAuditLogs(page = 1) {
    if (!window.AGENT_CONFIG.isAdmin) return;
    currentAuditPage = page;
    const limit = 20;

    const tbody = document.getElementById('auditLogsTableBody');
    if (!tbody) return;
    tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:30px;color:var(--agent-text-muted);"><i class="fas fa-spinner fa-spin"></i> Đang tải nhật ký kiểm toán...</td></tr>';

    try {
        const res = await fetch(`${window.AGENT_CONFIG.endpoints.auditLogs}?page=${page}&limit=${limit}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        if (data.status === 'success' && data.data) {
            renderAuditLogsTable(data.data.items || [], data.data.total || 0, page, limit);
        }
    } catch (err) {
        console.error('Lỗi tải audit logs:', err);
        tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:30px;color:var(--agent-rose);">Không thể lấy nhật ký kiểm toán từ máy chủ.</td></tr>';
    }
}

function formatAuditAction(action) {
    const act = String(action || '').trim();
    const actionMap = {
        'LOGIN': 'Đăng nhập',
        'LOGOUT': 'Đăng xuất',
        'CLASSIFY_FILE': 'AI Phân loại dữ liệu',
        'ClassifyFile': 'AI Phân loại dữ liệu',
        'CONFIRM_CLASSIFICATION': 'Xác nhận loại dữ liệu',
        'MAP_SCHEMA': 'Ánh xạ dữ liệu',
        'VALIDATE_DATA': 'Kiểm tra dữ liệu',
        'ValidateDataset': 'Kiểm tra schema / dữ liệu',
        'EXECUTE_JOB': 'Thực thi xử lý dữ liệu',
        'ExecuteWorkflow': 'Thực thi luồng dữ liệu tự động',
        'SYNC_JOB': 'Đồng bộ hệ thống ngoài',
        'SYNC_EXTERNAL': 'Đồng bộ hệ thống ngoài',
        'ExternalDataSync': 'Đồng bộ hệ thống ngoài',
        'RETRY_SYNC': 'Thử lại đồng bộ',
        'RetryExternalSync': 'Thử lại đồng bộ',
        'CREATE_CONNECTOR': 'Tạo cổng kết nối',
        'CreateConnectorConfig': 'Cấu hình cổng kết nối',
        'UPDATE_CONNECTOR': 'Cập nhật cổng kết nối',
        'TOGGLE_CONNECTOR': 'Bật/Tắt cổng kết nối',
        'ToggleConnectorStatus': 'Bật/Tắt cổng kết nối',
        'TEST_CONNECTOR': 'Kiểm tra kết nối',
        'TestConnectorConnection': 'Kiểm tra kết nối ngoài',
        'CREATE_APPROVAL_REQUEST': 'Tạo yêu cầu phê duyệt',
        'APPROVE_REQUEST': 'Phê duyệt yêu cầu',
        'ApproveRequest': 'Phê duyệt yêu cầu',
        'REJECT_REQUEST': 'Từ chối yêu cầu',
        'RejectRequest': 'Từ chối yêu cầu',
        'CANCEL_REQUEST': 'Hủy yêu cầu phê duyệt',
        'PURGE_TEST_DATA': '🧹 Dọn dẹp dữ liệu kiểm thử',
        'SensitiveDataMaskTest': 'Kiểm tra mặt nạ bảo mật',
        'AssignDepartmentTask': 'Phân bổ việc cho Phòng ban',
        'UnauthorizedAccessAttempt': 'Truy cập trái phép (Bị chặn)',
        'UnauthorizedApproveAttempt': 'Duyệt trái quyền (Bị chặn)',
        'UnauthorizedAuditLogsAccess': 'Xem nhật ký trái phép (Bị chặn)',
        'UnauthorizedViewApproval': 'Xem phê duyệt trái quyền (Bị chặn)',
        'UnauthorizedAssignTask': 'Giao việc trái quyền (Bị chặn)',
        'UnauthorizedUpdateTaskStatus': 'Cập nhật task trái quyền (Bị chặn)',
        'UnauthorizedConnectorCreation': 'Tạo kết nối trái quyền (Bị chặn)',
        'SubmitSocialReplyPublish': 'Gửi duyệt trả lời trực tiếp MXH',
        'ExecuteSocialReplyPublish': 'Đăng trả lời trực tiếp lên MXH',
        'BlockedUnapprovedSocialPublish': 'Chặn đăng MXH chưa qua duyệt 4 mắt',
        'ConnectYouTubeOAuth': 'Kết nối kênh YouTube OAuth 2.0',
        'ConfigureFacebookPublisher': 'Cấu hình Facebook Fanpage Publisher',
        'ToggleFacebookAutoReplyLevel1': 'Bật/Tắt Tự động trả lời Facebook Cấp 1',
        'ExchangeFacebookLongLivedToken': 'Nâng cấp Facebook Long-Lived Token',
        'HideFacebookComment': '🛡️ Ẩn bình luận độc hại trên Facebook',
        'AutoReplyFacebookLevel1': '🤖 Tự động trả lời Facebook (Cấp 1 - Xanh)',
        'ReceiveFacebookWebhookComment': '⚡ Nhận bình luận thời gian thực (FB Webhook)'
    };
    return actionMap[act] || act || '—';
}

function renderAuditLogsTable(items, total, page, limit) {
    const tbody = document.getElementById('auditLogsTableBody');
    tbody.innerHTML = '';

    if (!items || items.length === 0) {
        tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:30px;color:var(--agent-text-muted);">Không có nhật ký kiểm toán nào.</td></tr>';
        document.getElementById('auditPaginationInfo').innerText = '0 kết quả';
        document.getElementById('btnAuditPrevPage').disabled = true;
        document.getElementById('btnAuditNextPage').disabled = true;
        return;
    }

    items.forEach(al => {
        const tr = document.createElement('tr');
        const isSuccess = (al.Status === 'Success');
        let detailsStr = '';
        if (al.DetailsJSON) {
            try {
                detailsStr = typeof al.DetailsJSON === 'object' ? JSON.stringify(al.DetailsJSON) : al.DetailsJSON;
            } catch(e) {
                detailsStr = String(al.DetailsJSON);
            }
        }

        const logId = al.AuditID || al.AuditLogID || '—';
        const timestamp = al.Timestamp || al.CreatedAt || '—';
        const actor = al.ActorName || al.ActorFullName || (al.ActorUsername ? al.ActorUsername : (al.ActorID ? 'Người dùng #' + al.ActorID : 'Hệ thống'));
        const actionLabel = formatAuditAction(al.ActionName || al.Action);
        const targetEntity = al.TargetEntity || '—';
        const targetId = (al.TargetID !== null && al.TargetID !== undefined && al.TargetID !== '') ? `#${al.TargetID}` : '';
        const targetStr = (targetEntity !== '—') ? (targetId ? `${targetEntity} (${targetId})` : targetEntity) : '—';
        const ip = (al.IPAddress && al.IPAddress !== '--') ? al.IPAddress : '127.0.0.1';

        tr.innerHTML = `
            <td><strong>#${logId}</strong></td>
            <td style="font-size:0.75rem;color:var(--agent-text-muted);">${timestamp}</td>
            <td><strong>${escapeHtml(actor)}</strong></td>
            <td><span style="font-weight:600;color:var(--agent-text-main);">${escapeHtml(actionLabel)}</span></td>
            <td>${escapeHtml(targetStr)}</td>
            <td><code>${escapeHtml(ip)}</code></td>
            <td>
                <span class="status-badge ${isSuccess ? 'badge-completed' : 'badge-failed'}">
                    ${isSuccess ? '<i class="fas fa-check"></i> Thành công' : '<i class="fas fa-ban"></i> Bị từ chối'}
                </span>
            </td>
            <td>
                <div style="font-size:0.75rem;max-width:220px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${escapeHtml(detailsStr || 'Không có chi tiết')}">
                    ${escapeHtml(detailsStr || '—')}
                </div>
            </td>
        `;
        tbody.appendChild(tr);
    });

    const totalPages = Math.ceil(total / limit) || 1;
    document.getElementById('auditPaginationInfo').innerText = `Trang ${page} / ${totalPages} (Tổng cộng ${total} logs)`;
    document.getElementById('btnAuditPrevPage').disabled = (page <= 1);
    document.getElementById('btnAuditNextPage').disabled = (page >= totalPages);
}

/* --------------------------------------------------------------------------
   TIỆN ÍCH MODAL VÀ FORMAT DỮ LIỆU
   -------------------------------------------------------------------------- */
function openConfirmModal(title, message, onConfirm, options = {}) {
    const titleEl = document.getElementById('confirmModalTitle');
    const msgEl = document.getElementById('confirmModalMessage');
    const submitBtn = document.getElementById('confirmModalSubmitBtn');
    const iconBox = document.getElementById('confirmModalIconBox');
    const iconEl = document.getElementById('confirmModalIcon');

    if (titleEl) titleEl.innerText = title || 'Xác nhận thao tác';
    if (msgEl) {
        if (typeof message === 'string' && (message.includes('<') || message.includes('&'))) {
            msgEl.innerHTML = message;
        } else {
            msgEl.innerText = message || 'Bạn có chắc chắn muốn thực hiện thao tác này?';
        }
    }

    const isDanger = options.danger ?? false;
    const confirmText = options.confirmText || (isDanger ? 'Xác nhận xóa' : 'Đồng ý');
    const confirmIcon = options.confirmIcon || (isDanger ? 'fas fa-trash-can' : 'fas fa-check');

    if (iconBox && iconEl) {
        iconBox.style.background = isDanger ? '#fee2e2' : '#e0f2fe';
        iconBox.style.color = isDanger ? '#ef4444' : '#0284c7';
        iconEl.className = isDanger ? 'fas fa-trash-can' : (options.icon || 'fas fa-triangle-exclamation');
    }

    if (submitBtn) {
        submitBtn.innerHTML = `<i class="${confirmIcon}"></i> ${confirmText}`;
        if (isDanger) {
            submitBtn.className = 'btn-agent btn-agent-danger';
            submitBtn.style.background = '#dc2626';
            submitBtn.style.borderColor = '#dc2626';
            submitBtn.style.color = '#ffffff';
        } else {
            submitBtn.className = 'btn-agent btn-agent-primary';
            submitBtn.style.background = '';
            submitBtn.style.borderColor = '';
            submitBtn.style.color = '';
        }
        submitBtn.onclick = async () => {
            closeModal('confirmModal');
            if (typeof onConfirm === 'function') {
                await onConfirm();
            }
        };
    }

    const modal = document.getElementById('confirmModal');
    if (modal) modal.classList.add('open');
}

function openModal(modalId) {
    const modal = document.getElementById(modalId);
    if (modal) modal.classList.add('open');
}
window.openModal = openModal;

function closeModal(modalId) {
    const modal = document.getElementById(modalId);
    if (modal) modal.classList.remove('open');
}
window.closeModal = closeModal;

// Hỗ trợ đóng modal khi bấm Escape hoặc click ra ngoài vùng backdrop
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        document.querySelectorAll('.agent-modal-overlay.open').forEach(m => m.classList.remove('open'));
    }
});

document.addEventListener('click', (e) => {
    if (e.target.classList.contains('agent-modal-overlay') && e.target.classList.contains('open')) {
        e.target.classList.remove('open');
    }
});
document.addEventListener('click', (e) => {
    if (e.target && e.target.classList && e.target.classList.contains('agent-modal-overlay')) {
        e.target.classList.remove('open');
    }
});

function formatStatusBadge(status) {
    const s = String(status || '').trim();
    switch (s) {
        case 'Received': return '<span class="status-badge badge-received"><i class="fas fa-inbox"></i> Tiếp nhận</span>';
        case 'Classified': return '<span class="status-badge badge-classified"><i class="fas fa-brain"></i> Đã phân loại</span>';
        case 'NeedsConfirmation': return '<span class="status-badge badge-needs-confirmation"><i class="fas fa-triangle-exclamation"></i> Cần xác nhận</span>';
        case 'Unrecognized': return '<span class="status-badge badge-unrecognized"><i class="fas fa-question-circle"></i> Chưa nhận diện</span>';
        case 'MixedDataDetected': return '<span class="status-badge badge-mixed-data"><i class="fas fa-layer-group"></i> Dữ liệu hỗn hợp</span>';
        case 'Validated': return '<span class="status-badge badge-validated"><i class="fas fa-check"></i> Đã xác thực</span>';
        case 'PartiallyValid': return '<span class="status-badge badge-partially-valid"><i class="fas fa-circle-exclamation"></i> Hợp lệ 1 phần</span>';
        case 'ValidatedWithExceptions': return '<span class="status-badge badge-partially-valid"><i class="fas fa-circle-exclamation"></i> Xác thực có ngoại lệ</span>';
        case 'NeedsReview': return '<span class="status-badge badge-needs-confirmation"><i class="fas fa-eye"></i> Cần rà soát</span>';
        case 'Executing': return '<span class="status-badge" style="background:#e0e7ff;color:#4338ca;"><i class="fas fa-spinner fa-spin"></i> Đang thực thi</span>';
        case 'PendingApproval': return '<span class="status-badge" style="background:#fef3c7;color:#b45309;"><i class="fas fa-clock"></i> Chờ duyệt</span>';
        case 'PendingApprovalWithExceptions': return '<span class="status-badge" style="background:#fef3c7;color:#b45309;"><i class="fas fa-triangle-exclamation"></i> Chờ duyệt (Có ngoại lệ)</span>';
        case 'Completed': return '<span class="status-badge badge-completed"><i class="fas fa-circle-check"></i> Hoàn tất</span>';
        case 'CompletedWithExceptions': return '<span class="status-badge" style="background:#fef9c3;color:#854d0e;"><i class="fas fa-circle-check"></i> Hoàn tất có ngoại lệ</span>';
        case 'CompletedNoNewRecords': return '<span class="status-badge" style="background:#e0f2fe;color:#0369a1;"><i class="fas fa-circle-info"></i> Không có bản ghi mới</span>';
        case 'SocialImported': return '<span class="status-badge badge-received"><i class="fas fa-inbox"></i> Đã nạp dữ liệu MXH</span>';
        case 'SocialAnalyzed': return '<span class="status-badge badge-completed"><i class="fas fa-brain"></i> Đã phân tích MXH</span>';
        case 'SocialTrendsAnalyzed': return '<span class="status-badge badge-completed"><i class="fas fa-chart-line"></i> Đã phân tích xu hướng</span>';
        case 'SocialAnalysisFailed': return '<span class="status-badge badge-failed"><i class="fas fa-circle-xmark"></i> Lỗi phân tích MXH</span>';
        case 'PartiallyCompleted': return '<span class="status-badge badge-partially-valid"><i class="fas fa-circle-exclamation"></i> Hoàn tất 1 phần</span>';
        case 'ExecutionFailed': return '<span class="status-badge badge-failed"><i class="fas fa-circle-xmark"></i> Lỗi thực thi</span>';
        case 'Failed': return '<span class="status-badge badge-failed"><i class="fas fa-circle-xmark"></i> Thất bại</span>';
        default: return `<span class="status-badge badge-pending">${escapeHtml(s)}</span>`;
    }
}

function formatApprovalActionType(action) {
    const act = String(action || '').trim();
    const map = {
        'GradeImportApproval': 'Phê duyệt Điểm học kỳ',
        'AcademicGradeApproval': 'Phê duyệt Điểm học kỳ',
        'FinancialRecordApproval': 'Phê duyệt Học phí / Tài chính',
        'EnrollmentApproval': 'Phê duyệt Hồ sơ Tuyển sinh',
        'SocialDatasetApproval': 'Phê duyệt Tập dữ liệu MXH',
        'DataIngestApproval': 'Phê duyệt Tiếp nhận Dữ liệu'
    };
    return map[act] || act;
}

function formatSyncStatusBadge(status) {
    const s = String(status || '').trim();
    switch (s) {
        case 'Succeeded': return '<span class="status-badge badge-succeeded"><i class="fas fa-circle-check"></i> Thành công</span>';
        case 'Failed': return '<span class="status-badge badge-failed"><i class="fas fa-circle-xmark"></i> Thất bại</span>';
        case 'UnknownOutcome': return '<span class="status-badge badge-unknown-outcome"><i class="fas fa-triangle-exclamation"></i> Chưa xác định kết quả gửi</span>';
        case 'InProgress': return '<span class="status-badge badge-in-progress"><i class="fas fa-spinner fa-spin"></i> Đang gửi dữ liệu</span>';
        case 'Pending': return '<span class="status-badge badge-pending"><i class="fas fa-clock"></i> Chờ gửi</span>';
        default: return `<span class="status-badge badge-pending">${escapeHtml(s)}</span>`;
    }
}

function formatApprovalStatusBadge(status) {
    const s = String(status || '').trim();
    switch (s) {
        case 'Pending': return '<span class="status-badge badge-needs-confirmation"><i class="fas fa-clock"></i> Chờ duyệt</span>';
        case 'Approved': return '<span class="status-badge badge-approved"><i class="fas fa-check"></i> Đã duyệt</span>';
        case 'Rejected': return '<span class="status-badge badge-rejected"><i class="fas fa-xmark"></i> Từ chối</span>';
        case 'Cancelled': return '<span class="status-badge badge-pending"><i class="fas fa-ban"></i> Đã hủy</span>';
        default: return `<span class="status-badge badge-pending">${escapeHtml(s)}</span>`;
    }
}

function formatBytes(bytes) {
    if (!bytes || bytes === 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
}

function escapeHtml(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

function showToast(message, type = 'info') {
    const container = document.getElementById('toastContainer');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `alert-card alert-${type}`;
    toast.style.cssText = 'min-width:280px;max-width:420px;box-shadow:0 8px 24px rgba(0,0,0,0.15);animation:toastIn 0.3s ease;margin-bottom:0;';
    
    let icon = 'info-circle';
    if (type === 'success') icon = 'circle-check';
    if (type === 'danger') icon = 'triangle-exclamation';
    if (type === 'warning') icon = 'radiation';

    toast.innerHTML = `
        <i class="fas fa-${icon} alert-icon"></i>
        <div class="alert-content">
            <div class="alert-desc" style="font-size:0.875rem;">${escapeHtml(message)}</div>
        </div>
    `;

    container.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateY(10px)';
        toast.style.transition = 'all 0.3s ease';
        setTimeout(() => toast.remove(), 300);
    }, 4500);
}

/* ==========================================================================
   CHUYÊN HỆ: TRUNG TÂM HỖ TRỢ RA QUYẾT ĐỊNH & ĐIỀU PHỐI PHÒNG BAN (AI DECISION SUPPORT)
   ========================================================================== */
let allDecisionDatasets = [];
let currentDecisionDatasetId = null;
let currentDecisionsData = null;
let activeDeptFilter = 'ALL';
let activePriorityFilter = 'ALL';
let activeSentimentFilter = 'ALL';
let decisionSupportCache = {};
let lastDecisionRenderSignature = {};

async function loadDecisionSupportTab(forceRefresh = false) {
    const selector = document.getElementById('dsDatasetSelector');
    if (!selector) return;

    if (allDecisionDatasets.length === 0) {
        selector.innerHTML = '<option value="">-- Đang tải danh sách bộ dữ liệu... --</option>';
    }

    try {
        allDecisionDatasets = await getSocialDatasetsCached(forceRefresh);
        if (allDecisionDatasets.length === 0) {
            selector.innerHTML = '<option value="">-- Chưa có bộ dữ liệu mạng xã hội nào --</option>';
            const listC = document.getElementById('dsDecisionsListContainer');
            if (listC) {
                listC.innerHTML = `
                    <div style="text-align:center;padding:48px 24px;background:#f8fafc;border:1px dashed var(--agent-border);border-radius:var(--agent-radius-md);">
                        <i class="fas fa-comments fa-3x" style="color:#818cf8;margin-bottom:12px;display:block;"></i>
                        <h3 style="font-size:1.1rem;color:var(--agent-text-main);margin-bottom:6px;">Chưa có Dữ liệu Mạng Xã hội nào</h3>
                        <p style="font-size:0.85rem;color:var(--agent-text-secondary);max-width:500px;margin:0 auto 16px;">
                            Vui lòng tải lên file dữ liệu mạng xã hội (Facebook, TikTok, Khảo sát) tại tab "Tiếp nhận & Phân loại". AI Agent sẽ tự động xử lý và đưa ra giải pháp quyết định tại đây.
                        </p>
                        <button class="btn-agent btn-agent-primary" onclick="switchTab('ingestion')">
                            <i class="fas fa-cloud-arrow-up"></i> Tải lên Dữ liệu Mạng Xã hội
                        </button>
                    </div>
                `;
            }
            return;
        }

        // Chỉ render lại options selector nếu danh sách thực sự đổi hoặc chưa có
        const targetIdValid = currentDecisionDatasetId && allDecisionDatasets.some(d => String(d.DatasetID) === String(currentDecisionDatasetId));
        if (!targetIdValid) {
            const analyzedFirst = allDecisionDatasets.find(
                d => d.AnalysisStatus === 'Analyzed' || d.AnalysisStatus === 'Partial'
            );
            currentDecisionDatasetId = (analyzedFirst || allDecisionDatasets[0]).DatasetID;
        }

        const expectedOptsHtml = allDecisionDatasets.map(d => {
            const isSel = (String(d.DatasetID) === String(currentDecisionDatasetId)) ? 'selected' : '';
            return `<option value="${d.DatasetID}" ${isSel}>#${d.DatasetID} - ${escapeHtml(d.DatasetName || 'Bộ dữ liệu mạng xã hội')} (${d.TotalPosts || 0} bài viết, ${d.TotalComments || 0} bình luận) - [${escapeHtml(d.AnalysisStatus || 'Imported')}]</option>`;
        }).join('');
        selector.innerHTML = expectedOptsHtml;
        selector.value = String(currentDecisionDatasetId);

        await loadDecisionSupportForDataset(currentDecisionDatasetId, { forceRefresh });

    } catch (err) {
        console.error('Lỗi khi tải danh sách dataset:', err);
        selector.innerHTML = '<option value="">-- Lỗi tải danh sách dữ liệu --</option>';
        showToast(`Không thể tải danh sách bộ dữ liệu: ${err.message}`, 'danger');
    }
}

async function onDecisionDatasetChanged(newDatasetId) {
    if (!newDatasetId) return;
    currentDecisionDatasetId = newDatasetId;
    if (typeof bindActiveFileToChat === 'function') {
        bindActiveFileToChat({ datasetId: Number(newDatasetId) });
    }
    await loadDecisionSupportForDataset(newDatasetId, { forceRefresh: false });
}

function applyDecisionSupportPayload(datasetId, dataObj, opts = {}) {
    currentDecisionsData = dataObj;
    if (typeof bindActiveFileToChat === 'function' && datasetId) {
        const dsName = (dataObj && dataObj.dataset_info && dataObj.dataset_info.DatasetName) || null;
        bindActiveFileToChat({ datasetId: Number(datasetId), fileName: dsName });
    }
    const decisions = currentDecisionsData.decisions || [];
    const summary = currentDecisionsData.summary || {};
    const sent = summary.sentiment_overview || {};
    const temporal = summary.temporal_overview || {};
    const topics = summary.topic_overview || [];

    // Tự động đặt lại toàn bộ bộ lọc về ALL khi nạp dữ liệu dataset mới để luôn hiển thị đầy đủ quyết định
    activeDeptFilter = 'ALL';
    activePriorityFilter = 'ALL';
    activeSentimentFilter = 'ALL';
    activeSearchKeyword = '';
    const deptSelect = document.getElementById('dsDeptFilterSelect');
    if (deptSelect) deptSelect.value = 'ALL';
    const sentSelect = document.getElementById('dsSentimentFilter');
    if (sentSelect) sentSelect.value = 'ALL';
    const priSelect = document.getElementById('dsPriorityFilter');
    if (priSelect) priSelect.value = 'ALL';
    const searchInput = document.getElementById('dsDecisionSearchInput');
    if (searchInput) searchInput.value = '';
    const btnGroup = document.getElementById('dsDeptFilterGroup');
    if (btnGroup) {
        btnGroup.querySelectorAll('button').forEach(btn => {
            btn.className = (btn.getAttribute('data-dept') === 'ALL')
                ? 'btn-agent btn-agent-sm btn-agent-primary'
                : 'btn-agent btn-agent-sm btn-agent-secondary';
        });
    }

    // 1. Cập nhật Badge trên Navigation Tab
    const tabBadge = document.getElementById('tabDecisionCountBadge');
    if (tabBadge) tabBadge.innerText = decisions.length;

    // 2. Cập nhật Metadata Badge
    const metaContainer = document.getElementById('dsDatasetMetadataBadge');
    if (metaContainer) {
        metaContainer.innerHTML = `
            <span class="status-badge" style="background:#e0e7ff;color:#3730a3;font-size:0.75rem;"><i class="fas fa-hashtag"></i> ID #${datasetId}</span>
            <span class="status-badge badge-completed" style="font-size:0.75rem;"><i class="fas fa-check-double"></i> Đã hoàn tất phân tích</span>
        `;
    }

    // 3. Cập nhật Pulse Metrics
    const totalSentCount = (sent.positive_count || 0) + (sent.negative_count || 0) + (sent.neutral_count || 0);
    const totalItems = totalSentCount > 0 ? totalSentCount : (currentDecisionsData.total_posts || 0);
    const metricDis = document.getElementById('metricTotalDiscussions');
    if (metricDis) metricDis.innerText = totalItems;
    const metricDetail = document.getElementById('metricPostsCommentsDetail');
    if (metricDetail) metricDetail.innerText = `${sent.positive_count || 0} tích cực, ${sent.negative_count || 0} tiêu cực, ${sent.neutral_count || 0} trung tính`;

    const posRatio = Math.round((sent.positive_ratio || 0) * 100);
    const metricPos = document.getElementById('metricPositiveRatio');
    if (metricPos) metricPos.innerText = `${posRatio}%`;
    const metricSentDet = document.getElementById('metricSentimentDetail');
    if (metricSentDet) metricSentDet.innerHTML = `Hài lòng: <strong>${sent.positive_count || 0}</strong> | Quan ngại: <strong>${sent.negative_count || 0}</strong>`;

    const radar = currentDecisionsData.crisis_radar;
    const riskIssuesCount = radar
        ? Number((radar.red_issues_count || 0) + (radar.yellow_issues_count || 0))
        : decisions.filter(d => d.issue_type === 'NegativeFeedback').length;
    let riskCardLabel = 'An toàn (Cấp 1)';
    let riskCardColor = '#047857';
    if (radar && radar.level === 'CRITICAL') {
        riskCardLabel = 'Báo động Đỏ (Cấp 3)';
        riskCardColor = '#b91c1c';
    } else if (radar && radar.level === 'WARNING') {
        riskCardLabel = 'Cảnh báo Vàng (Cấp 2)';
        riskCardColor = '#b45309';
    } else if (temporal.trend_direction === 'Increasing_Negative') {
        riskCardLabel = 'Cảnh báo tăng tiêu cực';
        riskCardColor = '#b91c1c';
    }
    const metricRisk = document.getElementById('metricRiskLevel');
    if (metricRisk) {
        metricRisk.innerText = riskCardLabel;
        metricRisk.style.color = riskCardColor;
    }
    const metricRiskDet = document.getElementById('metricRiskDetail');
    if (metricRiskDet) {
        metricRiskDet.innerText = riskIssuesCount > 0
            ? `${riskIssuesCount} vấn đề rủi ro cần xử lý`
            : 'Không có rủi ro nổi bật';
    }

    const metricDec = document.getElementById('metricTotalDecisions');
    if (metricDec) metricDec.innerText = decisions.length;
    const uniqueDepts = new Set(decisions.map(d => d.target_department || 'Chung'));
    const metricDecDet = document.getElementById('metricDecisionsDetail');
    if (metricDecDet) metricDecDet.innerText = `Phân bổ cho ${uniqueDepts.size} phòng ban`;

    // 3b. Cập nhật Ma trận Cảnh báo Khủng hoảng & ROI Banner
    const banner = document.getElementById('crisisRadarBanner');
    if (banner && radar) {
        banner.style.display = 'block';
        banner.style.borderLeft = `5px solid ${radar.border || '#10b981'}`;
        banner.style.background = radar.bg || '#f0fdf4';

        const badge = document.getElementById('crisisRadarBadge');
        if (badge) {
            badge.style.background = radar.border ? `${radar.border}22` : '#dcfce7';
            badge.style.color = radar.color || '#15803d';
            badge.innerHTML = `<i class="fas fa-radiation"></i> ${escapeHtml(radar.title || 'VÙNG AN TOÀN TRUYỀN THÔNG')}`;
        }

        const desc = document.getElementById('crisisRadarDesc');
        if (desc) {
            desc.innerHTML = `<strong>Đánh giá rủi ro:</strong> ${escapeHtml(radar.description || '')}`;
        }

        // Cập nhật Trực quan hóa Ma trận 3 Cấp độ Khủng hoảng (Crisis Severity Matrix Stages)
        const stagesContainer = document.getElementById('crisisMatrixStagesContainer');
        if (stagesContainer) {
            const stages = radar.matrix_stages || [
                { stage: 1, code: 'Cấp 1', label: 'Xanh (An toàn)', sla: '48 - 72h', authority: 'Bộ phận Truyền thông', count: radar.green_issues_count || 0, color: '#10b981', active: radar.level === 'STABLE' },
                { stage: 2, code: 'Cấp 2', label: 'Vàng (Rủi ro)', sla: '24 - 48h', authority: 'Trưởng phòng chuyên môn', count: radar.yellow_issues_count || 0, color: '#f59e0b', active: radar.level === 'WARNING' },
                { stage: 3, code: 'Cấp 3', label: 'Đỏ (Khủng hoảng)', sla: '2 - 4h', authority: 'Ban Giám Hiệu', count: radar.red_issues_count || 0, color: '#ef4444', active: radar.level === 'CRITICAL' }
            ];

            stagesContainer.innerHTML = `
                <div style="font-size:0.75rem;font-weight:700;color:#475569;text-transform:uppercase;width:100%;display:flex;justify-content:space-between;align-items:center;">
                    <span><i class="fas fa-sitemap" style="color:#4f46e5;"></i> Ma trận Phân cấp Khủng hoảng & Kịch bản Ứng phó chuẩn Bộ GD&ĐT:</span>
                    <span style="font-size:0.72rem;color:#64748b;font-weight:600;">(Quy chế Quản trị Dư luận Nhà trường)</span>
                </div>
                <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(240px, 1fr));gap:10px;width:100%;margin-top:6px;">
                    ${stages.map(stg => {
                        const isActive = Boolean(stg.active);
                        const borderStyle = isActive ? `2px solid ${stg.color}` : '1px solid #e2e8f0';
                        const bgStyle = isActive ? (stg.stage === 3 ? '#fee2e2' : (stg.stage === 2 ? '#fef3c7' : '#dcfce7')) : '#ffffff';
                        const badgeBg = stg.stage === 3 ? '#ef4444' : (stg.stage === 2 ? '#f59e0b' : '#10b981');
                        return `
                            <div style="background:${bgStyle};border:${borderStyle};border-radius:8px;padding:10px 12px;display:flex;flex-direction:column;gap:4px;box-shadow:${isActive ? '0 2px 8px rgba(0,0,0,0.08)' : 'none'};">
                                <div style="display:flex;justify-content:space-between;align-items:center;">
                                    <span style="font-size:0.78rem;font-weight:800;color:#1e293b;display:flex;align-items:center;gap:6px;">
                                        <span style="background:${badgeBg};color:#ffffff;padding:2px 8px;border-radius:10px;font-size:0.7rem;">${escapeHtml(stg.code)}</span>
                                        ${escapeHtml(stg.label)}
                                    </span>
                                    ${isActive ? `<span style="font-size:0.68rem;background:#1e1b4b;color:#ffffff;padding:2px 6px;border-radius:4px;font-weight:700;"><i class="fas fa-bolt"></i> HIỆN TẠI</span>` : `<span style="font-size:0.7rem;color:#64748b;">${stg.count} vấn đề</span>`}
                                </div>
                                <div style="font-size:0.72rem;color:#475569;margin-top:2px;">
                                    <div><i class="fas fa-stopwatch" style="color:#64748b;width:14px;"></i> <strong>SLA:</strong> ${escapeHtml(stg.sla)}</div>
                                    <div><i class="fas fa-user-shield" style="color:#64748b;width:14px;"></i> <strong>Thẩm quyền:</strong> ${escapeHtml(stg.authority)}</div>
                                </div>
                            </div>
                        `;
                    }).join('')}
                </div>
            `;
        }
    }

    // 4. Cập nhật Topic Pills
    const topicsContainer = document.getElementById('dsTopicsPillsContainer');
    if (topicsContainer) {
        if (topics.length === 0) {
            topicsContainer.innerHTML = '<span style="font-size:0.8rem;color:var(--agent-text-muted);">Không có dữ liệu phân loại chủ đề.</span>';
        } else {
            topicsContainer.innerHTML = topics.map(t => {
                const posPct = Math.round((t.positive_ratio || 0) * 100);
                return `
                    <div style="background:#ffffff;border:1px solid var(--agent-border);border-radius:18px;padding:4px 12px;font-size:0.78rem;display:flex;align-items:center;gap:6px;box-shadow:0 1px 3px rgba(0,0,0,0.03);">
                        <strong style="color:var(--agent-text-main);">${escapeHtml(t.topic)}</strong>
                        <span style="background:#f1f5f9;color:var(--agent-text-secondary);padding:1px 6px;border-radius:10px;font-size:0.72rem;">${t.volume || (t.post_count + t.comment_count)} ý kiến</span>
                        <span style="background:${posPct >= 80 ? '#ecfdf5' : '#fffbeb'};color:${posPct >= 80 ? '#047857' : '#b45309'};padding:1px 6px;border-radius:10px;font-weight:600;font-size:0.72rem;">${posPct}% tích cực</span>
                    </div>
                `;
            }).join('');
        }
    }

    // 5. Render Decisions
    renderDecisionCardsFiltered();

    // 6. Trực quan hóa Sơ đồ tròn Cảm xúc và Điểm nóng Phòng ban (cập nhật tại chỗ, không destroy giật)
    if (typeof renderDecisionSupportCharts === 'function') {
        renderDecisionSupportCharts(sent, topics, decisions, Boolean(opts.skipChartAnimation));
    }
}

async function loadDecisionSupportForDataset(datasetId, opts = {}) {
    const listContainer = document.getElementById('dsDecisionsListContainer');
    if (!listContainer) return;

    const forceRefresh = Boolean(opts && opts.forceRefresh);
    const silent = Boolean(opts && opts.silent);
    const cached = !forceRefresh ? decisionSupportCache[datasetId] : null;
    const cachedSig = lastDecisionRenderSignature[datasetId] || null;

    if (cached) {
        // Nếu đang hiển thị đúng dataset này rồi thì chỉ đồng bộ ngầm; nếu từ dataset khác sang thì vẽ ngay từ cache (0ms)
        const alreadyDisplayed = currentDecisionsData
            && String(currentDecisionsData.dataset_id) === String(datasetId)
            && !listContainer.querySelector('.fa-spinner');
        if (!alreadyDisplayed) {
            applyDecisionSupportPayload(datasetId, cached, { skipChartAnimation: true });
        }
    } else if (!silent) {
        listContainer.innerHTML = `
            <div style="text-align:center;padding:40px;color:var(--agent-text-secondary);">
                <i class="fas fa-spinner fa-spin fa-2x" style="color:#4f46e5;margin-bottom:8px;display:block;"></i>
                AI Agent đang tổng hợp dữ liệu và sinh các phương án quyết định...
            </div>
        `;
    }

    try {
        const res = await fetch(`/api/v1/social/datasets/${datasetId}/decision-support`);
        const payload = await res.json().catch(() => ({}));
        if (!res.ok) {
            throw new Error(payload.message || `HTTP ${res.status}`);
        }

        const freshData = payload.data || payload;
        freshData.dataset_id = freshData.dataset_id || Number(datasetId);
        const freshSig = JSON.stringify(freshData);
        decisionSupportCache[datasetId] = freshData;

        // Chỉ render lại DOM nếu chưa có trên màn hình hoặc dữ liệu/trạng thái thực sự có thay đổi
        const currentlyOnScreen = currentDecisionsData
            && String(currentDecisionsData.dataset_id) === String(datasetId)
            && !listContainer.querySelector('.fa-spinner');
        if (!currentlyOnScreen || freshSig !== cachedSig || freshSig !== lastDecisionRenderSignature[datasetId]) {
            lastDecisionRenderSignature[datasetId] = freshSig;
            applyDecisionSupportPayload(datasetId, freshData, { skipChartAnimation: Boolean(cached || currentlyOnScreen) });
        }
    } catch (err) {
        console.error('Lỗi khi tải kết quả ra quyết định:', err);
        if (!cached) {
            listContainer.innerHTML = `
                <div style="font-size:0.85rem;color:var(--agent-rose);background:#fee2e2;padding:16px;border-radius:8px;">
                    <i class="fas fa-circle-exclamation"></i> Không thể tải kết quả Hỗ trợ Ra Quyết định: ${escapeHtml(err.message)}
                </div>
            `;
        }
    }
}

function filterDecisionsByDept(dept) {
    // Bấm lại đúng phòng ban đang chọn sẽ hủy lọc quay về ALL
    if (activeDeptFilter === dept && dept !== 'ALL') {
        activeDeptFilter = 'ALL';
    } else {
        activeDeptFilter = dept;
    }

    const btnGroup = document.getElementById('dsDeptFilterGroup');
    if (btnGroup) {
        btnGroup.querySelectorAll('button').forEach(btn => {
            const bDept = btn.getAttribute('data-dept');
            btn.className = (bDept === activeDeptFilter) ? 'btn-agent btn-agent-sm btn-agent-primary' : 'btn-agent btn-agent-sm btn-agent-secondary';
        });
    }
    const select = document.getElementById('dsDeptFilterSelect');
    if (select && select.value !== activeDeptFilter) {
        select.value = activeDeptFilter;
    }
    renderDecisionCardsFiltered();
}

function decisionMatchesSentiment(d, sentiment) {
    if (!sentiment || sentiment === 'ALL') return true;
    const target = String(sentiment).toLowerCase();
    const cits = Array.isArray(d.evidence_citations) ? d.evidence_citations : [];
    const hasCitMatch = cits.some(c => String(c.sentiment || '').toLowerCase() === target);
    if (target === 'negative') {
        return d.issue_type === 'NegativeFeedback'
            || d.crisis_level === 'LEVEL_2_YELLOW'
            || d.crisis_level === 'LEVEL_3_RED'
            || hasCitMatch;
    }
    if (target === 'positive') {
        return d.issue_type === 'PositiveStrength' || hasCitMatch;
    }
    if (target === 'neutral') {
        return hasCitMatch || (!d.issue_type && d.crisis_level === 'LEVEL_1_GREEN');
    }
    return true;
}

function filterDecisionsBySentiment(sentiment) {
    if (activeSentimentFilter === sentiment && sentiment !== 'ALL') {
        activeSentimentFilter = 'ALL';
    } else {
        activeSentimentFilter = sentiment || 'ALL';
    }
    const sentSelect = document.getElementById('dsSentimentFilter');
    if (sentSelect && sentSelect.value !== activeSentimentFilter) {
        sentSelect.value = activeSentimentFilter;
    }
    renderDecisionCardsFiltered();
}

function filterDecisionsByPriority(pri) {
    // Bấm lại đúng mức ưu tiên đang chọn sẽ hủy lọc quay về ALL
    if (activePriorityFilter === pri && pri !== 'ALL') {
        activePriorityFilter = 'ALL';
    } else {
        activePriorityFilter = pri;
    }

    const select = document.getElementById('dsPriorityFilter');
    if (select && select.value !== activePriorityFilter) {
        select.value = activePriorityFilter;
    }
    renderDecisionCardsFiltered();
}

function resetDecisionFilters() {
    activeDeptFilter = 'ALL';
    activePriorityFilter = 'ALL';
    activeSentimentFilter = 'ALL';
    activeSearchKeyword = '';

    const deptSelect = document.getElementById('dsDeptFilterSelect');
    if (deptSelect) deptSelect.value = 'ALL';

    const sentSelect = document.getElementById('dsSentimentFilter');
    if (sentSelect) sentSelect.value = 'ALL';

    const priSelect = document.getElementById('dsPriorityFilter');
    if (priSelect) priSelect.value = 'ALL';

    const searchInput = document.getElementById('dsDecisionSearchInput');
    if (searchInput) searchInput.value = '';

    const btnGroup = document.getElementById('dsDeptFilterGroup');
    if (btnGroup) {
        btnGroup.querySelectorAll('button').forEach(btn => {
            btn.className = (btn.getAttribute('data-dept') === 'ALL')
                ? 'btn-agent btn-agent-sm btn-agent-primary'
                : 'btn-agent btn-agent-sm btn-agent-secondary';
        });
    }

    renderDecisionCardsFiltered();
    showToast('Đã đặt lại bộ lọc, hiển thị toàn bộ quyết định.', 'info');
}

function renderDecisionCardsFiltered() {
    const listContainer = document.getElementById('dsDecisionsListContainer');
    if (!listContainer || !currentDecisionsData) return;

    let decisions = currentDecisionsData.decisions || [];
    const totalCount = decisions.length;

    if (activeDeptFilter !== 'ALL') {
        decisions = decisions.filter(d => (d.target_department || 'Chung') === activeDeptFilter);
    }
    if (activeSentimentFilter !== 'ALL') {
        decisions = decisions.filter(d => decisionMatchesSentiment(d, activeSentimentFilter));
    }
    if (activePriorityFilter !== 'ALL') {
        decisions = decisions.filter(d => (d.priority || 'Medium') === activePriorityFilter);
    }
    if (typeof activeSearchKeyword === 'string' && activeSearchKeyword) {
        decisions = decisions.filter(d => {
            const title = (d.title || '').toLowerCase();
            const rat = (d.rationale || '').toLowerCase();
            const dept = (d.target_department || '').toLowerCase();
            const props = (d.proposals || []).join(' ').toLowerCase();
            const cits = (d.evidence_citations || []).map(c => c.snippet || '').join(' ').toLowerCase();
            return title.includes(activeSearchKeyword) || rat.includes(activeSearchKeyword) || dept.includes(activeSearchKeyword) || props.includes(activeSearchKeyword) || cits.includes(activeSearchKeyword);
        });
    }

    if (decisions.length === 0) {
        listContainer.innerHTML = `
            <div style="text-align:center;padding:36px 20px;background:#ffffff;border:1px dashed var(--agent-border);border-radius:var(--agent-radius-md);color:var(--agent-text-secondary);">
                <i class="fas fa-filter fa-2x" style="color:var(--agent-text-muted);margin-bottom:8px;display:block;"></i>
                <div style="font-size:0.95rem;font-weight:700;color:var(--agent-text-main);margin-bottom:4px;">
                    Không tìm thấy quyết định nào phù hợp với bộ lọc hiện tại
                </div>
                <div style="font-size:0.83rem;color:var(--agent-text-muted);margin-bottom:14px;">
                    (Đang lọc: Phòng ban = <strong style="color:var(--agent-teal);">${escapeHtml(activeDeptFilter)}</strong>, Cảm xúc = <strong style="color:var(--agent-teal);">${escapeHtml(activeSentimentFilter)}</strong>, Mức độ ưu tiên = <strong style="color:var(--agent-teal);">${escapeHtml(activePriorityFilter)}</strong>)
                </div>
                <button type="button" class="btn-agent btn-agent-primary btn-agent-sm" onclick="resetDecisionFilters()">
                    <i class="fas fa-rotate-left"></i> Đặt lại bộ lọc (Hiển thị đầy đủ ${totalCount} quyết định)
                </button>
            </div>
        `;
        return;
    }

    listContainer.innerHTML = decisions.map((d, idx) => {
        const pri = d.priority || 'Medium';
        const isHigh = (pri === 'High');
        const isLow = (pri === 'Low');
        const priColor = isHigh ? 'var(--agent-rose)' : (isLow ? 'var(--agent-emerald)' : 'var(--agent-amber)');
        const priBg = isHigh ? '#fee2e2' : (isLow ? '#dcfce7' : '#fef3c7');
        const priIcon = isHigh ? 'fa-bolt' : (isLow ? 'fa-check' : 'fa-circle-info');
        const dept = d.target_department || 'Chung';
        const timeframe = d.timeframe || 'Trong tháng';
        const proposals = Array.isArray(d.proposals) ? d.proposals : [];
        const citations = Array.isArray(d.evidence_citations) ? d.evidence_citations : [];

        return `
            <div class="agent-card" style="padding:18px 20px;border-left:5px solid ${priColor};box-shadow:0 2px 8px rgba(0,0,0,0.04);margin-bottom:12px;">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:10px;flex-wrap:wrap;gap:8px;">
                    <div style="font-weight:700;font-size:0.95rem;color:var(--agent-text-main);max-width:70%;">
                        <span style="color:#4f46e5;">#${idx + 1}.</span> ${escapeHtml(d.title || 'Quyết định hành động')}
                    </div>
                    <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
                        ${(() => {
                            const st = d.status || 'Proposed';
                            if (st === 'Resolved') return `<span style="font-size:0.75rem;background:#d1fae5;color:#065f46;padding:4px 12px;border-radius:14px;font-weight:700;"><i class="fas fa-check-circle"></i> Đã hoàn thành</span>`;
                            if (st === 'InProgress') return `<span style="font-size:0.75rem;background:#fef3c7;color:#b45309;padding:4px 12px;border-radius:14px;font-weight:700;"><i class="fas fa-gears"></i> Đang thực thi (Đã duyệt)</span>`;
                            if (st === 'PendingApproval') return `<span style="font-size:0.75rem;background:#ede9fe;color:#5b21b6;padding:4px 12px;border-radius:14px;font-weight:700;"><i class="fas fa-hourglass-half"></i> Chờ Kiểm duyệt AI</span>`;
                            if (st === 'Rejected') return `<span style="font-size:0.75rem;background:#fee2e2;color:#991b1b;padding:4px 12px;border-radius:14px;font-weight:700;"><i class="fas fa-circle-xmark"></i> Bị từ chối duyệt</span>`;
                            return `<span style="font-size:0.75rem;background:#e0e7ff;color:#3730a3;padding:4px 12px;border-radius:14px;font-weight:700;"><i class="fas fa-file-lines"></i> Đề xuất mới</span>`;
                        })()}
                        <span style="font-size:0.75rem;background:#e0e7ff;color:#3730a3;padding:4px 12px;border-radius:14px;font-weight:700;">
                            <i class="fas fa-building"></i> ${escapeHtml(dept)}
                        </span>
                        <span style="font-size:0.75rem;background:${priBg};color:${priColor};padding:4px 12px;border-radius:14px;font-weight:700;">
                            <i class="fas ${priIcon}"></i> Ưu tiên: ${escapeHtml(pri)}
                        </span>
                        <span style="font-size:0.75rem;background:${d.crisis_bg || (d.crisis_level === 'LEVEL_3_RED' ? '#fee2e2' : (d.crisis_level === 'LEVEL_2_YELLOW' ? '#fef3c7' : '#dcfce7'))};color:${d.crisis_color || (d.crisis_level === 'LEVEL_3_RED' ? '#b91c1c' : (d.crisis_level === 'LEVEL_2_YELLOW' ? '#b45309' : '#047857'))};padding:4px 12px;border-radius:14px;font-weight:800;border:1px solid ${d.crisis_color ? d.crisis_color + '55' : '#cbd5e1'};">
                            <i class="fas ${d.crisis_level === 'LEVEL_3_RED' ? 'fa-triangle-exclamation' : (d.crisis_level === 'LEVEL_2_YELLOW' ? 'fa-circle-exclamation' : 'fa-shield-halved')}"></i> ${escapeHtml(d.crisis_code || (d.crisis_level === 'LEVEL_3_RED' ? 'Cấp 3 - Đỏ' : (d.crisis_level === 'LEVEL_2_YELLOW' ? 'Cấp 2 - Vàng' : 'Cấp 1 - Xanh')))}
                        </span>
                        <span style="font-size:0.75rem;background:#f1f5f9;color:var(--agent-text-muted);padding:4px 12px;border-radius:14px;">
                            <i class="fas fa-clock"></i> ${escapeHtml(timeframe)}
                        </span>
                    </div>
                </div>

                ${d.rationale ? `
                    <div style="font-size:0.83rem;color:var(--agent-text-main);background:#f8fafc;padding:12px 14px;border-radius:6px;margin-bottom:12px;border-left:3px solid #4f46e5;line-height:1.5;">
                        <strong style="color:#4338ca;"><i class="fas fa-lightbulb" style="color:#f59e0b;"></i> Căn cứ nghiệp vụ của AI Agent:</strong> ${escapeHtml(d.rationale)}
                    </div>
                ` : ''}

                ${d.crisis_protocol ? `
                    <div style="font-size:0.8rem;color:#1e293b;background:#ffffff;border:1px solid ${d.crisis_color ? d.crisis_color + '44' : '#e2e8f0'};border-left:4px solid ${d.crisis_color || '#4f46e5'};padding:10px 14px;border-radius:6px;margin-bottom:12px;box-shadow:0 1px 3px rgba(0,0,0,0.02);">
                        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;flex-wrap:wrap;gap:6px;">
                            <strong style="color:${d.crisis_color || '#4f46e5'};font-size:0.8rem;">
                                <i class="fas fa-file-shield"></i> Quy trình ứng phó theo cấp độ: ${escapeHtml(d.crisis_name || d.crisis_code || 'Ma trận khủng hoảng')}
                            </strong>
                            <div style="font-size:0.72rem;color:#64748b;display:flex;gap:12px;">
                                <span><i class="fas fa-stopwatch" style="color:#64748b;"></i> <strong>SLA:</strong> ${escapeHtml(d.crisis_sla || '24-48 giờ')}</span>
                                <span><i class="fas fa-user-shield" style="color:#64748b;"></i> <strong>Thẩm quyền:</strong> ${escapeHtml(d.crisis_authority || 'Trưởng phòng')}</span>
                            </div>
                        </div>
                        <div style="font-size:0.78rem;color:#475569;line-height:1.45;">
                            ${escapeHtml(d.crisis_protocol)}
                        </div>
                    </div>
                ` : ''}

                ${proposals.length > 0 ? `
                    <div style="margin-bottom:12px;">
                        <div style="font-size:0.78rem;font-weight:700;color:#4f46e5;text-transform:uppercase;margin-bottom:6px;display:flex;align-items:center;gap:6px;">
                            <i class="fas fa-list-check"></i> Kế hoạch giải pháp thực thi cụ thể:
                        </div>
                        <ul style="margin:0;padding-left:22px;font-size:0.83rem;color:var(--agent-text-main);line-height:1.6;">
                            ${proposals.map(act => `<li><strong>${escapeHtml(act)}</strong></li>`).join('')}
                        </ul>
                    </div>
                ` : ''}

                ${citations.length > 0 ? `
                    <div style="background:#f8fafc;border:1px dashed var(--agent-border);padding:10px 14px;border-radius:6px;margin-bottom:12px;">
                        <div style="font-size:0.74rem;font-weight:700;color:var(--agent-text-secondary);text-transform:uppercase;margin-bottom:6px;display:flex;align-items:center;gap:6px;">
                            <i class="fas fa-quote-left" style="color:#4f46e5;"></i> Bằng chứng trích dẫn trực tiếp từ file dữ liệu (${citations.length}):
                        </div>
                        <div style="display:flex;flex-direction:column;gap:6px;">
                            ${citations.map(c => `
                                <div style="font-size:0.78rem;color:var(--agent-text-main);padding-left:10px;border-left:2px solid var(--agent-teal);line-height:1.45;">
                                    <span style="font-weight:600;color:#4f46e5;">[${c.item_type === 'comment' ? 'Bình luận' : 'Bài viết'} #${c.item_id || '--'}]:</span>
                                    <em>"${escapeHtml(c.snippet || '')}"</em>
                                    <span style="font-size:0.72rem;color:var(--agent-text-muted);margin-left:6px;">(${escapeHtml(c.topic || '')} • Cảm xúc: ${escapeHtml(c.sentiment || '')} • Tương tác: ${c.engagement || 0})</span>
                                </div>
                            `).join('')}
                        </div>
                    </div>
                ` : ''}

                ${(d.status === 'Rejected' && d.dispatch_notes) ? `
                    <div style="background:#fef2f2;border:1px solid #fecaca;border-left:4px solid #dc2626;padding:10px 14px;border-radius:6px;margin-bottom:12px;font-size:0.8rem;color:#991b1b;">
                        <strong><i class="fas fa-triangle-exclamation"></i> Lý do từ chối từ Kiểm duyệt Hành động AI:</strong> ${escapeHtml(d.dispatch_notes)}
                    </div>
                ` : ''}

                <div style="display:flex;justify-content:flex-end;align-items:center;gap:10px;margin-top:8px;padding-top:10px;border-top:1px solid #f1f5f9;flex-wrap:wrap;">
                    ${(() => {
                        const recId = d.recommendation_id;
                        const st = d.status || 'Proposed';
                        const ticketCode = d.ticket_code;
                        const dispatchedTo = d.dispatched_to;

                        if (st === 'Resolved') {
                            return `
                                <span style="font-size:0.8rem;color:#059669;font-weight:600;margin-right:auto;display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                                    <i class="fas fa-circle-check"></i> Nhiệm vụ đã hoàn tất bởi ${escapeHtml(dept)}
                                    ${ticketCode ? `<span class="status-badge" style="background:#ecfdf5;color:#047857;font-size:0.72rem;padding:2px 8px;border-radius:12px;"><i class="fas fa-ticket"></i> #${escapeHtml(ticketCode)}</span>` : ''}
                                </span>
                                <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="changeRecommendationStatus(${recId}, 'InProgress', '${escapeHtml(dept)}')">
                                    <i class="fas fa-rotate-left"></i> Mở lại xử lý
                                </button>
                            `;
                        } else if (st === 'InProgress') {
                            return `
                                <span style="font-size:0.8rem;color:#b45309;font-weight:600;margin-right:auto;display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                                    <i class="fas fa-gears"></i> Đã được duyệt — ${escapeHtml(dept)} đang thực thi
                                    ${ticketCode ? `<span class="status-badge" style="background:#e0e7ff;color:#3730a3;font-size:0.72rem;padding:2px 8px;border-radius:12px;font-weight:700;"><i class="fas fa-ticket"></i> #${escapeHtml(ticketCode)}</span>` : ''}
                                    ${dispatchedTo ? `<span style="font-size:0.75rem;color:#475569;font-weight:500;">(Đầu mối: <strong>${escapeHtml(dispatchedTo)}</strong>)</span>` : ''}
                                </span>
                                <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="promptRerouteDepartment(${recId}, '${escapeHtml(dept)}')">
                                    <i class="fas fa-share-nodes"></i> Đổi phòng ban
                                </button>
                                <button class="btn-agent btn-agent-success btn-agent-sm" onclick="changeRecommendationStatus(${recId}, 'Resolved', '${escapeHtml(dept)}')">
                                    <i class="fas fa-check-double"></i> Đánh dấu Hoàn thành
                                </button>
                            `;
                        } else if (st === 'PendingApproval') {
                            return `
                                <span style="font-size:0.8rem;color:#5b21b6;font-weight:600;margin-right:auto;display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                                    <i class="fas fa-shield-halved"></i> Đã chuyển sang Kiểm duyệt Hành động AI
                                    ${ticketCode ? `<span class="status-badge" style="background:#ede9fe;color:#5b21b6;font-size:0.72rem;padding:2px 8px;border-radius:12px;font-weight:700;"><i class="fas fa-ticket"></i> #${escapeHtml(ticketCode)}</span>` : ''}
                                    ${dispatchedTo ? `<span style="font-size:0.75rem;color:#475569;font-weight:500;">(Gửi tới: <strong>${escapeHtml(dept)}</strong>)</span>` : ''}
                                </span>
                                <button class="btn-agent btn-agent-sm" onclick="goToApprovalsForCurrentDataset()" style="background:#7c3aed;color:#fff;border:none;">
                                    <i class="fas fa-arrow-right"></i> Sang Tab Kiểm Duyệt xử lý
                                </button>
                            `;
                        } else {
                            return `
                                <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="promptRerouteDepartment(${recId}, '${escapeHtml(dept)}')">
                                    <i class="fas fa-share-nodes"></i> Đổi phòng ban
                                </button>
                                <button class="btn-agent btn-agent-primary btn-agent-sm" onclick="openDispatchTicketModal(${recId}, ${idx})" style="background:#4338ca;box-shadow:0 2px 6px rgba(67,56,202,0.3);">
                                    <i class="fas fa-paper-plane"></i> ${st === 'Rejected' ? 'Điều chỉnh & Phát lệnh lại' : 'Phát lệnh điều phối (Gửi Kiểm duyệt)'}
                                </button>
                            `;
                        }
                    })()}
                </div>
            </div>
        `;
    }).join('');
}


async function changeRecommendationStatus(recId, newStatus, dept) {
    if (!recId) {
        showToast('Không tìm thấy mã khuyến nghị để cập nhật.', 'warning');
        return;
    }
    try {
        const res = await fetch(`/api/v1/social/recommendations/${recId}/status`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({status: newStatus, department: dept})
        });
        const data = await res.json();
        if (data.status === 'success') {
            showToast(data.message, 'success');
            if (currentDecisionDatasetId) {
                await loadDecisionSupportForDataset(currentDecisionDatasetId, { forceRefresh: true, silent: true });
            }
        } else {
            showToast(data.message || 'Lỗi khi cập nhật trạng thái', 'danger');
        }
    } catch (err) {
        showToast(`Lỗi mạng: ${err.message}`, 'danger');
    }
}

function promptRerouteDepartment(recId, currentDept) {
    if (!recId) {
        showToast('Không tìm thấy mã nhiệm vụ để chuyển giao.', 'warning');
        return;
    }
    const depts = [
        "Phòng Đào tạo - Khảo thí",
        "Phòng Công tác Sinh viên",
        "Phòng Tài chính",
        "Phòng Quản lý dự án - Quản trị",
        "Văn phòng trường (Tổ chức - Hành chính)",
        "Trung tâm Tư vấn Tuyển sinh",
        "Trung tâm Hợp tác Doanh nghiệp",
        "Trung tâm Tin học - Ngoại ngữ - Kỹ năng",
        "Trung tâm Văn hóa - Nghệ thuật",
        "Trung tâm Y tế",
        "Trung tâm Giáo dục Chính trị - Quốc phòng",
        "Chung"
    ];
    const selectList = depts.map(d => `<option value="${escapeHtml(d)}" ${d === currentDept ? 'selected' : ''}>${escapeHtml(d)}</option>`).join('');
    
    const modalHtml = `
        <div id="rerouteModal" style="position:fixed;inset:0;background:rgba(0,0,0,0.5);display:flex;align-items:center;justify-content:center;z-index:9999;">
            <div style="background:#fff;border-radius:12px;padding:24px;max-width:440px;width:90%;box-shadow:0 10px 25px rgba(0,0,0,0.15);">
                <h4 style="margin:0 0 12px 0;font-size:1.05rem;color:#1e293b;display:flex;align-items:center;gap:8px;">
                    <i class="fas fa-building-circle-arrow-right" style="color:#4f46e5;"></i> Chuyển giao Phòng ban Xử lý
                </h4>
                <p style="font-size:0.85rem;color:#64748b;margin-bottom:16px;">
                    Chọn đơn vị chuyên trách tiếp nhận và thực thi giải pháp cho phản ánh này:
                </p>
                <select id="rerouteDeptSelect" class="form-select" style="width:100%;padding:8px 12px;border:1px solid #cbd5e1;border-radius:6px;margin-bottom:20px;font-size:0.9rem;">
                    ${selectList}
                </select>
                <div style="display:flex;justify-content:flex-end;gap:10px;">
                    <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="document.getElementById('rerouteModal').remove()">Hủy</button>
                    <button class="btn-agent btn-agent-primary btn-agent-sm" onclick="confirmReroute(${recId})">Xác nhận chuyển</button>
                </div>
            </div>
        </div>
    `;
    const old = document.getElementById('rerouteModal');
    if (old) old.remove();
    document.body.insertAdjacentHTML('beforeend', modalHtml);
}

async function confirmReroute(recId) {
    const select = document.getElementById('rerouteDeptSelect');
    if (!select) return;
    const newDept = select.value;
    document.getElementById('rerouteModal').remove();
    await changeRecommendationStatus(recId, 'InProgress', newDept);
}


/* --------------------------------------------------------------------------
   XUẤT BÁO CÁO LÃNH ĐẠO (EXECUTIVE BRIEFING REPORT DÀNH CHO BAN GIÁM HIỆU)
   -------------------------------------------------------------------------- */
let currentExecutiveReportMarkdown = '';

async function openExecutiveReportModal() {
    if (!currentDecisionsData && !currentDecisionDatasetId) {
        showToast('Vui lòng chọn một bộ dữ liệu đã phân tích để tạo báo cáo.', 'warning');
        return;
    }

    const modal = document.getElementById('executiveReportModal');
    if (!modal) return;
    openModal('executiveReportModal');

    const body = document.getElementById('executiveReportModalBody');
    if (body) {
        body.innerHTML = `
            <div style="text-align:center;padding:50px 20px;color:var(--agent-text-secondary);">
                <i class="fas fa-spinner fa-spin fa-2x" style="color:#4f46e5;margin-bottom:12px;display:block;"></i>
                <div style="font-weight:700;color:#1e293b;font-size:1rem;margin-bottom:4px;">Đang trích xuất Báo cáo Lãnh đạo Ban Giám Hiệu...</div>
                <div style="font-size:0.8rem;color:#64748b;">Đang tổng hợp dữ liệu lắng nghe mạng xã hội, phân cấp khủng hoảng và ma trận điều phối phòng ban.</div>
            </div>
        `;
    }

    let brief = null;
    const targetDatasetId = currentDecisionDatasetId || (currentDecisionsData && currentDecisionsData.dataset_id);
    if (targetDatasetId) {
        try {
            const res = await fetch(`/api/v1/social/datasets/${targetDatasetId}/executive-brief`);
            if (res.ok) {
                const json = await res.json();
                if (json.status === 'success' && json.data) {
                    brief = json.data;
                }
            }
        } catch (err) {
            console.warn('Lỗi gọi API executive-brief:', err);
        }
    }

    // Fallback dựng trực tiếp từ currentDecisionsData nếu API chưa trả về
    if (!brief && currentDecisionsData) {
        const decisions = currentDecisionsData.decisions || [];
        const summary = currentDecisionsData.summary || {};
        const sent = summary.sentiment_overview || {};
        const radar = currentDecisionsData.crisis_radar || {};
        const now = new Date();
        const docNum = `${Math.floor(100 + (targetDatasetId ? targetDatasetId % 900 : Math.random() * 900))}/TTr-AI-BGH`;
        const dateStr = `Hà Nội, ngày ${now.getDate()} tháng ${now.getMonth() + 1} năm ${now.getFullYear()}`;

        // Nhóm theo phòng ban
        const deptMap = {};
        decisions.forEach(d => {
            const dept = d.target_department || 'Chung';
            if (!deptMap[dept]) deptMap[dept] = { total: 0, red: 0, yellow: 0, green: 0 };
            deptMap[dept].total++;
            if (d.crisis_level === 'LEVEL_3_RED') deptMap[dept].red++;
            else if (d.crisis_level === 'LEVEL_2_YELLOW') deptMap[dept].yellow++;
            else deptMap[dept].green++;
        });
        const deptRanking = Object.entries(deptMap).map(([k, v]) => ({ department: k, ...v })).sort((a, b) => b.total - a.total);

        // Top hotspots
        const topics = summary.topic_overview || [];
        const hotspots = topics.filter(t => (t.negative_count || 0) > 0).slice(0, 3).map(t => {
            const md = decisions.find(d => d.category === t.topic);
            return {
                topic: t.topic,
                negative_count: t.negative_count,
                total_volume: t.volume,
                negative_pct: `${Math.round((t.negative_ratio || 0) * 100)}%`,
                department: md ? md.target_department : 'Chung',
                crisis_level: md ? (md.crisis_code || 'Cấp 2') : 'Cấp 2',
                root_cause: md && md.inferences && md.inferences[0] ? md.inferences[0] : 'Cần rà soát quy trình',
                citations: md && md.evidence_citations ? md.evidence_citations.slice(0, 2) : []
            };
        });

        brief = {
            document_number: docNum,
            date_string: dateStr,
            metadata: currentDecisionsData.metadata || {},
            sentiment_summary: sent,
            crisis_radar: radar,
            hotspots: hotspots,
            department_ranking: deptRanking,
            decisions: decisions,
            strategic_recommendations: [
                "Chỉ đạo các Trưởng đơn vị nghiêm túc thực hiện quy trình một cửa điện tử, xử lý dứt điểm các phiếu điều phối đúng thời hạn cam kết SLA.",
                "Tăng cường giám sát thời gian thực đối với các chủ đề nhạy cảm (Học phí, Đào tạo, Cơ sở vật chất) để dập tắt nguy cơ khủng hoảng trước 4 giờ.",
                "Chuẩn hóa kênh phát ngôn chính thống: Chỉ có Người phát ngôn Nhà trường hoặc cán bộ được ủy quyền mới được đại diện trả lời công khai.",
                "Khen thưởng kịp thời các đơn vị có tỷ lệ người học hài lòng cao và thời gian khắc phục sự cố nhanh chóng."
            ],
            markdown_content: ''
        };
    }

    if (!brief) {
        if (body) body.innerHTML = '<div style="text-align:center;padding:30px;color:#ef4444;">Không thể tạo báo cáo lúc này. Vui lòng thử lại.</div>';
        return;
    }

    currentExecutiveReportMarkdown = brief.markdown_content || '';
    renderExecutiveReportHtml(brief);
}

function renderExecutiveReportHtml(brief) {
    const body = document.getElementById('executiveReportModalBody');
    if (!body) return;

    const sent = brief.sentiment_summary || {};
    const radar = brief.crisis_radar || {};
    const decisions = brief.decisions || [];
    const hotspots = brief.hotspots || [];
    const deptRanking = brief.department_ranking || [];
    const stratRecs = brief.strategic_recommendations || [];
    const curTime = new Date().toLocaleString('vi-VN');

    const totalDiscussions = (sent.positive_count || 0) + (sent.negative_count || 0) + (sent.neutral_count || 0);
    const posRatioPct = Math.round((sent.positive_ratio || 0) * 100);
    const negRatioPct = Math.round((sent.negative_ratio || 0) * 100);

    const crisisColor = radar.color || '#10b981';
    const crisisBg = radar.bg || '#f0fdf4';
    const crisisBorder = radar.border || '#86efac';

    body.innerHTML = `
        <div style="max-width:820px;margin:0 auto;color:#1e293b;line-height:1.6;font-family:inherit;">
            <!-- TIÊU NGỮ & QUỐC HIỆU CHUẨN VĂN THƯ NHÀ TRƯỜNG -->
            <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:20px;border-bottom:2px solid #1e293b;padding-bottom:14px;flex-wrap:wrap;gap:12px;">
                <div style="text-align:center;">
                    <div style="font-size:0.82rem;font-weight:700;color:#1e293b;text-transform:uppercase;">TRƯỜNG ĐẠI HỌC CÔNG NGHỆ & GIÁO DỤC</div>
                    <div style="font-size:0.75rem;font-weight:600;color:#475569;">TRUNG TÂM ĐIỀU PHỐI AI & TÍCH HỢP DỮ LIỆU</div>
                    <div style="font-size:0.75rem;color:#64748b;margin-top:4px;">Số: <strong>${escapeHtml(brief.document_number)}</strong></div>
                </div>
                <div style="text-align:center;">
                    <div style="font-size:0.85rem;font-weight:700;color:#1e293b;text-transform:uppercase;">CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM</div>
                    <div style="font-size:0.78rem;font-weight:700;color:#1e293b;border-bottom:1px solid #1e293b;display:inline-block;padding-bottom:2px;">Độc lập - Tự do - Hạnh phúc</div>
                    <div style="font-size:0.75rem;color:#64748b;font-style:italic;margin-top:6px;">${escapeHtml(brief.date_string)}</div>
                </div>
            </div>

            <div style="text-align:center;margin-bottom:22px;">
                <h2 style="font-size:1.35rem;font-weight:800;color:#1e1b4b;margin:6px 0;text-transform:uppercase;line-height:1.3;">
                    TỜ TRÌNH BÁO CÁO TỔNG HỢP Ý KIẾN NGƯỜI HỌC<br>& PHƯƠNG ÁN ĐIỀU PHỐI HÀNH ĐỘNG CÁC PHÒNG BAN
                </h2>
                <div style="font-size:0.86rem;color:#4338ca;font-weight:700;margin-top:4px;">Kính gửi: Hội đồng Điều hành & Ban Giám hiệu Nhà trường</div>
                <div style="font-size:0.75rem;color:#64748b;font-style:italic;margin-top:2px;">(Trích xuất tự động từ Hệ thống AI Agentic Decision Support lúc: ${curTime})</div>
            </div>

            <!-- PHẦN 1: TỔNG QUAN CHỈ SỐ CẢM XÚC & MA TRẬN KHỦNG HOẢNG -->
            <div style="margin-bottom:22px;">
                <h4 style="font-size:0.95rem;font-weight:800;color:#4338ca;margin-bottom:10px;text-transform:uppercase;border-left:4px solid #4338ca;padding-left:8px;">
                    I. TỔNG QUAN CHỈ SỐ CẢM XÚC & MA TRẬN KHỦNG HOẢNG
                </h4>
                <div style="display:grid;grid-template-columns:repeat(3, 1fr);gap:12px;margin-bottom:12px;">
                    <div style="background:#f8fafc;border:1px solid #e2e8f0;padding:12px;border-radius:8px;text-align:center;">
                        <div style="font-size:0.72rem;color:#64748b;font-weight:700;text-transform:uppercase;">Tổng Thảo Luận</div>
                        <div style="font-size:1.5rem;font-weight:800;color:#1e293b;">${totalDiscussions.toLocaleString()}</div>
                        <div style="font-size:0.72rem;color:#64748b;">Khảo sát từ mạng xã hội</div>
                    </div>
                    <div style="background:#ecfdf5;border:1px solid #a7f3d0;padding:12px;border-radius:8px;text-align:center;">
                        <div style="font-size:0.72rem;color:#065f46;font-weight:700;text-transform:uppercase;">Tỷ Lệ Hài Lòng</div>
                        <div style="font-size:1.5rem;font-weight:800;color:#047857;">${posRatioPct}%</div>
                        <div style="font-size:0.72rem;color:#059669;">${sent.positive_count || 0} ý kiến tích cực</div>
                    </div>
                    <div style="background:#fef2f2;border:1px solid #fecaca;padding:12px;border-radius:8px;text-align:center;">
                        <div style="font-size:0.72rem;color:#991b1b;font-weight:700;text-transform:uppercase;">Ý Kiến Quan Ngại</div>
                        <div style="font-size:1.5rem;font-weight:800;color:#b91c1c;">${negRatioPct}%</div>
                        <div style="font-size:0.72rem;color:#b91c1c;">${sent.negative_count || 0} phản ánh cần xử lý</div>
                    </div>
                </div>

                <!-- BANNER RADAR KHỦNG HOẢNG -->
                <div style="background:${crisisBg};border:1px solid ${crisisBorder};border-left:5px solid ${crisisColor};padding:12px 16px;border-radius:8px;">
                    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                        <div style="display:flex;align-items:center;gap:8px;">
                            <span class="status-badge" style="background:#ffffff;color:${crisisColor};font-weight:800;font-size:0.78rem;padding:3px 10px;border-radius:12px;border:1px solid ${crisisBorder};">
                                ${escapeHtml(radar.title || 'ĐÁNH GIÁ NGUY CƠ KHỦNG HOẢNG')}
                            </span>
                        </div>
                        <div style="font-size:0.75rem;color:#475569;display:flex;gap:12px;">
                            <span><i class="fas fa-stopwatch"></i> <strong>SLA:</strong> ${escapeHtml(radar.sla || '24 - 48 giờ')}</span>
                            <span><i class="fas fa-user-shield"></i> <strong>Thẩm quyền:</strong> ${escapeHtml(radar.authority || 'Trưởng phòng chuyên trách')}</span>
                        </div>
                    </div>
                    <div style="font-size:0.82rem;color:#1e293b;margin-top:6px;line-height:1.5;">
                        ${escapeHtml(radar.description || '')}
                    </div>
                </div>
            </div>

            <!-- PHẦN 2: TOP ĐIỂM NÓNG PHẢN ÁNH CẦN LƯU Ý -->
            ${hotspots.length > 0 ? `
                <div style="margin-bottom:22px;">
                    <h4 style="font-size:0.95rem;font-weight:800;color:#4338ca;margin-bottom:10px;text-transform:uppercase;border-left:4px solid #4338ca;padding-left:8px;">
                        II. TOP ĐIỂM NÓNG PHẢN ÁNH NGƯỜI HỌC CẦN LƯU Ý
                    </h4>
                    <div style="display:flex;flex-direction:column;gap:10px;">
                        ${hotspots.map((h, i) => `
                            <div style="background:#f8fafc;border:1px solid #e2e8f0;border-left:4px solid #ef4444;border-radius:6px;padding:12px 14px;">
                                <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;flex-wrap:wrap;gap:6px;">
                                    <div style="font-weight:700;font-size:0.88rem;color:#0f172a;">
                                        ${i + 1}. Chủ đề: <strong>${escapeHtml(h.topic)}</strong> (${escapeHtml(h.department)})
                                    </div>
                                    <div style="display:flex;gap:6px;">
                                        <span class="status-badge" style="background:#fee2e2;color:#991b1b;font-size:0.72rem;font-weight:700;">
                                            ${escapeHtml(h.crisis_level)}
                                        </span>
                                        <span class="status-badge" style="background:#ede9fe;color:#5b21b6;font-size:0.72rem;font-weight:700;">
                                            ${h.negative_count}/${h.total_volume} ý kiến (${h.negative_pct})
                                        </span>
                                    </div>
                                </div>
                                <div style="font-size:0.8rem;color:#334155;margin-bottom:6px;">
                                    <strong>Nhận định nguyên nhân gốc rễ (AI Inference):</strong> ${escapeHtml(h.root_cause)}
                                </div>
                                ${h.citations && h.citations.length > 0 ? `
                                    <div style="font-size:0.75rem;color:#475569;background:#ffffff;border:1px dashed #cbd5e1;padding:6px 10px;border-radius:4px;">
                                        <i class="fas fa-quote-left" style="color:#94a3b8;"></i> <em>"${escapeHtml(h.citations[0].snippet || '')}"</em>
                                    </div>
                                ` : ''}
                            </div>
                        `).join('')}
                    </div>
                </div>
            ` : ''}

            <!-- PHẦN 3: PHÂN BỔ KHỐI LƯỢNG THEO PHÒNG BAN -->
            ${deptRanking.length > 0 ? `
                <div style="margin-bottom:22px;">
                    <h4 style="font-size:0.95rem;font-weight:800;color:#4338ca;margin-bottom:10px;text-transform:uppercase;border-left:4px solid #4338ca;padding-left:8px;">
                        III. PHÂN BỔ KHỐI LƯỢNG CÔNG VIỆC THEO PHÒNG BAN CHUYÊN TRÁCH
                    </h4>
                    <table style="width:100%;border-collapse:collapse;font-size:0.8rem;border:1px solid #cbd5e1;">
                        <thead>
                            <tr style="background:#f1f5f9;border-bottom:2px solid #cbd5e1;">
                                <th style="padding:8px 10px;border:1px solid #cbd5e1;text-align:left;">Đơn vị tiếp nhận</th>
                                <th style="padding:8px 10px;border:1px solid #cbd5e1;text-align:center;width:100px;">Tổng nhiệm vụ</th>
                                <th style="padding:8px 10px;border:1px solid #cbd5e1;text-align:center;width:100px;color:#991b1b;">Cấp 3 (Đỏ)</th>
                                <th style="padding:8px 10px;border:1px solid #cbd5e1;text-align:center;width:100px;color:#92400e;">Cấp 2 (Vàng)</th>
                                <th style="padding:8px 10px;border:1px solid #cbd5e1;text-align:center;width:100px;color:#166534;">Cấp 1 (Xanh)</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${deptRanking.map(d => `
                                <tr>
                                    <td style="padding:8px 10px;border:1px solid #cbd5e1;font-weight:700;color:#1e293b;">
                                        <i class="fas fa-building" style="color:#6366f1;width:16px;"></i> ${escapeHtml(d.department)}
                                    </td>
                                    <td style="padding:8px 10px;border:1px solid #cbd5e1;text-align:center;font-weight:800;color:#1e1b4b;">
                                        ${d.total}
                                    </td>
                                    <td style="padding:8px 10px;border:1px solid #cbd5e1;text-align:center;font-weight:700;color:#ef4444;">
                                        ${d.red > 0 ? `<span style="background:#fee2e2;padding:2px 8px;border-radius:10px;">${d.red}</span>` : '0'}
                                    </td>
                                    <td style="padding:8px 10px;border:1px solid #cbd5e1;text-align:center;font-weight:700;color:#f59e0b;">
                                        ${d.yellow > 0 ? `<span style="background:#fef3c7;padding:2px 8px;border-radius:10px;">${d.yellow}</span>` : '0'}
                                    </td>
                                    <td style="padding:8px 10px;border:1px solid #cbd5e1;text-align:center;font-weight:700;color:#10b981;">
                                        ${d.green > 0 ? `<span style="background:#dcfce7;padding:2px 8px;border-radius:10px;">${d.green}</span>` : '0'}
                                    </td>
                                </tr>
                            `).join('')}
                        </tbody>
                    </table>
                </div>
            ` : ''}

            <!-- PHẦN 4: BẢNG MA TRẬN PHÂN PHỐI GIẢI PHÁP & ĐIỀU PHỐI HÀNH ĐỘNG -->
            <div style="margin-bottom:22px;">
                <h4 style="font-size:0.95rem;font-weight:800;color:#4338ca;margin-bottom:10px;text-transform:uppercase;border-left:4px solid #4338ca;padding-left:8px;">
                    IV. MA TRẬN PHÂN PHỐI GIẢI PHÁP & CHỈ ĐẠO CHO CÁC PHÒNG BAN
                </h4>
                <table style="width:100%;border-collapse:collapse;font-size:0.78rem;border:1px solid #cbd5e1;">
                    <thead>
                        <tr style="background:#f1f5f9;border-bottom:2px solid #cbd5e1;">
                            <th style="padding:8px;border:1px solid #cbd5e1;text-align:center;width:32px;">STT</th>
                            <th style="padding:8px;border:1px solid #cbd5e1;text-align:left;width:125px;">Phòng ban</th>
                            <th style="padding:8px;border:1px solid #cbd5e1;text-align:center;width:80px;">Ticket</th>
                            <th style="padding:8px;border:1px solid #cbd5e1;text-align:center;width:75px;">Cấp độ</th>
                            <th style="padding:8px;border:1px solid #cbd5e1;text-align:left;">Vấn đề & Căn cứ AI</th>
                            <th style="padding:8px;border:1px solid #cbd5e1;text-align:left;">Kế hoạch giải pháp</th>
                            <th style="padding:8px;border:1px solid #cbd5e1;text-align:center;width:75px;">Thời hạn</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${decisions.map((d, i) => `
                            <tr>
                                <td style="padding:6px;border:1px solid #cbd5e1;text-align:center;font-weight:700;">${i + 1}</td>
                                <td style="padding:6px;border:1px solid #cbd5e1;font-weight:700;color:#4338ca;">${escapeHtml(d.target_department || 'Chung')}</td>
                                <td style="padding:6px;border:1px solid #cbd5e1;text-align:center;font-size:0.72rem;font-weight:600;color:#3730a3;">
                                    ${d.ticket_code ? escapeHtml(d.ticket_code) : '<span style="color:#94a3b8;">Chưa phát</span>'}
                                </td>
                                <td style="padding:6px;border:1px solid #cbd5e1;text-align:center;">
                                    <span class="status-badge" style="background:${d.crisis_bg || '#f1f5f9'};color:${d.crisis_color || '#475569'};font-size:0.68rem;font-weight:800;padding:2px 6px;">
                                        ${escapeHtml(d.crisis_code || (d.priority === 'High' ? 'Cấp 3' : 'Cấp 2'))}
                                    </span>
                                </td>
                                <td style="padding:6px;border:1px solid #cbd5e1;">
                                    <strong>${escapeHtml(d.title)}</strong><br>
                                    <span style="font-size:0.72rem;color:#475569;">${escapeHtml(d.rationale || '')}</span>
                                </td>
                                <td style="padding:6px;border:1px solid #cbd5e1;">
                                    <ul style="margin:0;padding-left:14px;font-size:0.75rem;">
                                        ${(d.proposals || []).map(p => `<li>${escapeHtml(p)}</li>`).join('')}
                                    </ul>
                                </td>
                                <td style="padding:6px;border:1px solid #cbd5e1;text-align:center;font-size:0.72rem;">${escapeHtml(d.timeframe || '1-2 tuần')}</td>
                            </tr>
                        `).join('')}
                    </tbody>
                </table>
            </div>

            <!-- PHẦN 5: KIẾN NGHỊ CHIẾN LƯỢC DÀNH CHO BAN GIÁM HIỆU -->
            <div style="margin-bottom:28px;">
                <h4 style="font-size:0.95rem;font-weight:800;color:#4338ca;margin-bottom:10px;text-transform:uppercase;border-left:4px solid #4338ca;padding-left:8px;">
                    V. KIẾN NGHỊ CHIẾN LƯỢC DÀNH CHO BAN GIÁM HIỆU
                </h4>
                <ol style="margin:0;padding-left:22px;font-size:0.83rem;color:#1e293b;line-height:1.7;">
                    ${stratRecs.map(r => `<li><strong>${escapeHtml(r)}</strong></li>`).join('')}
                </ol>
            </div>

            <!-- CHỮ KÝ PHÊ DUYỆT -->
            <div style="display:flex;justify-content:space-between;margin-top:36px;padding-top:20px;text-align:center;font-size:0.85rem;page-break-inside:avoid;">
                <div style="width:40%;">
                    <strong>CÁN BỘ PHỤ TRÁCH DỮ LIỆU</strong><br>
                    <span style="font-size:0.75rem;color:#64748b;font-style:italic;">(Ký & ghi rõ họ tên)</span>
                    <div style="height:60px;"></div>
                    <div style="font-weight:600;color:#1e293b;">Trung tâm Điều phối AI</div>
                </div>
                <div style="width:40%;">
                    <strong>BAN GIÁM HIỆU PHÊ DUYỆT</strong><br>
                    <span style="font-size:0.75rem;color:#64748b;font-style:italic;">(Ký, đóng dấu & duyệt triển khai)</span>
                    <div style="height:60px;"></div>
                    <div style="font-weight:600;color:#1e293b;">Hiệu trưởng / Phó Hiệu trưởng</div>
                </div>
            </div>
        </div>
    `;
}

function printExecutiveReport() {
    window.print();
}

function copyExecutiveReportToClipboard() {
    let text = currentExecutiveReportMarkdown;
    if (!text && currentDecisionsData) {
        const decisions = currentDecisionsData.decisions || [];
        text = `# BÁO CÁO PHÂN TÍCH Ý KIẾN NGƯỜI HỌC VÀ KẾ HOẠCH HÀNH ĐỘNG\n\n`;
        decisions.forEach((d, i) => {
            text += `## #${i+1}. [${d.target_department}] ${d.title}\n`;
            text += `- **Ưu tiên:** ${d.priority} | **Cấp độ:** ${d.crisis_code || 'Cấp 2'}\n`;
            text += `- **Căn cứ AI:** ${d.rationale}\n`;
            text += `- **Hành động đề xuất:**\n`;
            (d.proposals || []).forEach(p => text += `  * ${p}\n`);
            text += `\n`;
        });
    }

    if (!text) {
        showToast('Chưa có nội dung báo cáo để sao chép.', 'warning');
        return;
    }

    navigator.clipboard.writeText(text).then(() => {
        showToast('Đã sao chép toàn bộ Báo cáo Lãnh đạo dạng văn bản Markdown vào Clipboard!', 'success');
    }).catch(e => {
        showToast('Không thể sao chép tự động: ' + e.message, 'danger');
    });
}


/* --------------------------------------------------------------------------
   CHỨC NĂNG DỌN DẸP & LÀM SẠCH DỮ LIỆU KIỂM THỬ (PURGE TEST DATA)
   -------------------------------------------------------------------------- */
async function openPurgeDataModal() {
    const modal = document.getElementById('purgeDataModal');
    if (!modal) return;

    // Reset preview
    document.getElementById('purgePreviewTotalJobs').innerText = '...';
    document.getElementById('purgePreviewApprovals').innerText = '...';
    document.getElementById('purgePreviewDuplicates').innerText = '...';
    const auditPreviewEl = document.getElementById('purgePreviewAuditLogs');
    if (auditPreviewEl) auditPreviewEl.innerText = '...';

    // Reset radio selection
    const radioKeep = document.querySelector('input[name="purgeMode"][value="keep_latest"]');
    if (radioKeep) radioKeep.checked = true;
    onPurgeModeChanged();

    modal.classList.add('open');

    // Fetch cleanup preview
    try {
        const previewUrl = (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.cleanupPreview) || '/agent/api/maintenance/cleanup-preview';
        const res = await fetch(previewUrl);
        const data = await res.json();
        if (data.status === 'success' && data.data) {
            document.getElementById('purgePreviewTotalJobs').innerText = Number(data.data.total_jobs || 0).toLocaleString();
            document.getElementById('purgePreviewApprovals').innerText = Number(data.data.pending_approvals || 0).toLocaleString();
            document.getElementById('purgePreviewDuplicates').innerText = Number(data.data.duplicate_datasets || 0).toLocaleString();
            const auditPreviewEl = document.getElementById('purgePreviewAuditLogs');
            if (auditPreviewEl) {
                auditPreviewEl.innerText = Number(data.data.obsolete_audit_logs || 0).toLocaleString();
            }
        }
    } catch (err) {
        console.error('Lỗi khi tải thông tin preview dọn dẹp:', err);
    }
}

function onPurgeModeChanged() {
    const mode = document.querySelector('input[name="purgeMode"]:checked')?.value || 'keep_latest';
    const lblKeep = document.getElementById('lblModeKeepLatest');
    const lblFull = document.getElementById('lblModeFullClean');
    if (mode === 'keep_latest') {
        if (lblKeep) {
            lblKeep.style.border = '2px solid #3b82f6';
            lblKeep.style.background = '#eff6ff';
        }
        if (lblFull) {
            lblFull.style.border = '1px solid #cbd5e1';
            lblFull.style.background = '#f8fafc';
        }
    } else {
        if (lblKeep) {
            lblKeep.style.border = '1px solid #cbd5e1';
            lblKeep.style.background = '#f8fafc';
        }
        if (lblFull) {
            lblFull.style.border = '2px solid #ef4444';
            lblFull.style.background = '#fef2f2';
        }
    }
}

async function executePurgeTestData() {
    const btn = document.getElementById('btnExecutePurge');
    const mode = document.querySelector('input[name="purgeMode"]:checked')?.value || 'keep_latest';

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang dọn dẹp...';
    }

    try {
        const purgeUrl = (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.purgeData) || '/agent/api/maintenance/purge-test-data';
        const res = await fetch(purgeUrl, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ mode: mode })
        });
        const result = await res.json();

        if (result.status === 'success') {
            closeModal('purgeDataModal');
            const d = result.data || {};
            const auditDeletedMsg = d.deleted_audit_logs ? `, ${d.deleted_audit_logs} nhật ký cũ` : '';
            const filesDeletedMsg = d.deleted_files ? `, ${d.deleted_files} tệp rác trong uploads` : '';
            showToast(
                `Dọn dẹp thành công! Đã xóa ${d.deleted_jobs || 0} Job rác, ${d.deleted_approvals || 0} phê duyệt, ${d.deleted_datasets || 0} dataset trùng${auditDeletedMsg}${filesDeletedMsg}.`,
                'success'
            );

            // Tự động làm mới số liệu toàn bộ Dashboard & đồng bộ danh sách tệp Chatbot tư vấn
            invalidateSocialDatasetsCache();
            activeFileChatContext = {
                jobId: null,
                datasetId: null,
                filePath: null,
                fileName: null,
                rowCount: 0,
                domainType: null
            };
            hasLoadedFileChatContext = false;
            if (typeof loadFileChatAvailableFiles === 'function') loadFileChatAvailableFiles();
            if (typeof loadDashboardStats === 'function') loadDashboardStats();
            if (typeof loadDecisionSupportTab === 'function') loadDecisionSupportTab(true);
            if (typeof loadJobs === 'function') loadJobs(1);
            if (typeof loadApprovals === 'function') loadApprovals(1);
            if (typeof loadAuditLogs === 'function') loadAuditLogs(1);
        } else {
            showToast(result.message || 'Lỗi khi dọn dẹp dữ liệu.', 'error');
        }
    } catch (err) {
        console.error('Lỗi khi thực thi dọn dẹp dữ liệu:', err);
        showToast('Không thể kết nối đến máy chủ để dọn dẹp dữ liệu.', 'error');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="fas fa-trash-can"></i> Xác nhận Dọn dẹp';
        }
    }
}


/* --------------------------------------------------------------------------
   MODULE TRỰC QUAN HÓA DỮ LIỆU: CHARTS CHO TRUNG TÂM RA QUYẾT ĐỊNH
   -------------------------------------------------------------------------- */
let sentimentDonutChartInstance = null;
let departmentChartInstance = null;
let currentChartDeptNames = [];

function renderDecisionSupportCharts(sent, topics, decisions, skipAnimation = false) {
    if (typeof Chart === 'undefined') {
        console.warn('Chart.js chưa được tải, bỏ qua vẽ biểu đồ.');
        return;
    }

    const posCount = Number(sent.positive_count || 0);
    const neuCount = Number(sent.neutral_count || 0);
    const negCount = Number(sent.negative_count || 0);
    const totalCount = posCount + neuCount + negCount;

    // 1. CẬP NHẬT TEXT VÀ LEGEND CHO SENTIMENT DONUT CHART
    const centerTotalEl = document.getElementById('donutCenterTotal');
    const centerLabelEl = document.getElementById('donutCenterLabel');
    if (centerTotalEl) centerTotalEl.innerText = totalCount > 0 ? totalCount.toLocaleString() : '0';
    if (centerLabelEl) {
        const rawLabel = sent.overall_sentiment_label || (neuCount >= posCount && neuCount >= negCount ? 'Trung tính' : (posCount > negCount ? 'Tích cực' : 'Tiêu cực'));
        const labelViMap = {
            'Positive': 'Tích cực',
            'Negative': 'Tiêu cực',
            'Neutral': 'Trung tính'
        };
        centerLabelEl.innerText = labelViMap[rawLabel] || `${rawLabel}`;
    }

    const legPosCount = document.getElementById('legPositiveCount');
    const legPosRatio = document.getElementById('legPositiveRatio');
    const legNeuCount = document.getElementById('legNeutralCount');
    const legNeuRatio = document.getElementById('legNeutralRatio');
    const legNegCount = document.getElementById('legNegativeCount');
    const legNegRatio = document.getElementById('legNegativeRatio');

    const pRatio = totalCount > 0 ? ((posCount / totalCount) * 100).toFixed(1) : '0';
    const nRatio = totalCount > 0 ? ((neuCount / totalCount) * 100).toFixed(1) : '0';
    const gRatio = totalCount > 0 ? ((negCount / totalCount) * 100).toFixed(1) : '0';

    if (legPosCount) legPosCount.innerText = posCount.toLocaleString();
    if (legPosRatio) legPosRatio.innerText = `${pRatio}%`;
    if (legNeuCount) legNeuCount.innerText = neuCount.toLocaleString();
    if (legNeuRatio) legNeuRatio.innerText = `${nRatio}%`;
    if (legNegCount) legNegCount.innerText = negCount.toLocaleString();
    if (legNegRatio) legNegRatio.innerText = `${gRatio}%`;

    // 2. LUÔN HỦY & VẼ LẠI SENTIMENT DONUT CHART MỚI HOÀN TOÀN MỖI LẦN PHÂN TÍCH
    const canvasDonut = document.getElementById('sentimentDonutChart');
    if (canvasDonut) {
        if (sentimentDonutChartInstance) {
            sentimentDonutChartInstance.destroy();
            sentimentDonutChartInstance = null;
        }
        const ctxDonut = canvasDonut.getContext('2d');
        sentimentDonutChartInstance = new Chart(ctxDonut, {
            type: 'doughnut',
            data: {
                labels: ['Tích cực (Positive)', 'Trung tính (Neutral)', 'Tiêu cực (Negative)'],
                datasets: [{
                    data: [posCount, neuCount, negCount],
                    backgroundColor: ['#3b82f6', '#f59e0b', '#ef4444'],
                    hoverBackgroundColor: ['#2563eb', '#d97706', '#dc2626'],
                    borderWidth: 3,
                    borderColor: '#ffffff',
                    hoverOffset: 8
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '72%',
                animation: skipAnimation ? false : { duration: 350 },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: 'rgba(15, 23, 42, 0.9)',
                        padding: 10,
                        cornerRadius: 8,
                        titleFont: { size: 12, weight: 'bold' },
                        bodyFont: { size: 12 },
                        callbacks: {
                            label: function(context) {
                                const val = context.raw || 0;
                                const dataArr = (context.dataset && context.dataset.data) || [];
                                const total = dataArr.reduce((acc, v) => acc + (Number(v) || 0), 0);
                                const pct = total > 0 ? ((val / total) * 100).toFixed(1) : 0;
                                return ` ${context.label}: ${val.toLocaleString()} (${pct}%)`;
                            }
                        }
                    }
                },
                onClick: (evt, elements) => {
                    if (elements && elements.length > 0) {
                        const index = elements[0].index;
                        onSentimentSliceClicked(index);
                    }
                }
            }
        });
    }

    // 3. TÍNH TOÁN DỮ LIỆU PHÂN BỔ PHÒNG BAN CHO HORIZONTAL BAR CHART
    const deptTopicMap = {
        'Chất lượng đào tạo': 'Phòng Đào tạo - Khảo thí',
        'Trải nghiệm sinh viên': 'Phòng Công tác Sinh viên',
        'Học phí và học bổng': 'Phòng Tài chính',
        'Cơ sở vật chất': 'Phòng Quản lý dự án - Quản trị',
        'Tuyển sinh': 'Trung tâm Tư vấn Tuyển sinh',
        'Khác': 'Văn phòng trường'
    };

    const deptCountsMap = {
        'Phòng Đào tạo - Khảo thí': 0,
        'Phòng Công tác Sinh viên': 0,
        'Phòng Tài chính': 0,
        'Phòng Quản lý dự án - Quản trị': 0,
        'Trung tâm Tư vấn Tuyển sinh': 0
    };

    topics.forEach(t => {
        const mappedDept = deptTopicMap[t.topic];
        if (mappedDept) {
            if (deptCountsMap[mappedDept] === undefined && Number(t.volume || t.comment_count || 0) > 0) {
                deptCountsMap[mappedDept] = 0;
            }
            if (deptCountsMap[mappedDept] !== undefined) {
                deptCountsMap[mappedDept] += Number(t.volume || t.comment_count || 0);
            }
        }
    });

    if (Object.values(deptCountsMap).every(v => v === 0) && decisions.length > 0) {
        decisions.forEach(d => {
            const dept = d.target_department;
            if (dept) {
                if (!deptCountsMap[dept]) deptCountsMap[dept] = 0;
                deptCountsMap[dept] += 1;
            }
        });
    }

    const shortLabelMap = {
        'Phòng Đào tạo - Khảo thí': 'Phòng Đào tạo',
        'Phòng Công tác Sinh viên': 'Phòng CTSV',
        'Phòng Tài chính': 'Phòng Tài chính',
        'Phòng Quản lý dự án - Quản trị': 'QL Dự án - CSVC',
        'Trung tâm Tư vấn Tuyển sinh': 'TT Tuyển sinh',
        'Văn phòng trường': 'Văn phòng trường'
    };
    currentChartDeptNames = Object.keys(deptCountsMap);
    const shortDeptNames = currentChartDeptNames.map(d => shortLabelMap[d] || d);
    const deptValues = currentChartDeptNames.map(dept => deptCountsMap[dept] || 0);
    const maxDeptVal = Math.max(1, ...deptValues);

    // 4. LUÔN HỦY & VẼ LẠI HORIZONTAL BAR CHART MỚI HOÀN TOÀN MỖI LẦN PHÂN TÍCH
    const canvasDept = document.getElementById('departmentWorkloadChart');
    if (canvasDept) {
        if (departmentChartInstance) {
            departmentChartInstance.destroy();
            departmentChartInstance = null;
        }
        const ctxDept = canvasDept.getContext('2d');
        const bgPalette = [
            'rgba(99, 102, 241, 0.85)',
            'rgba(16, 185, 129, 0.85)',
            'rgba(245, 158, 11, 0.85)',
            'rgba(239, 68, 68, 0.85)',
            'rgba(14, 165, 233, 0.85)',
            'rgba(100, 116, 139, 0.85)'
        ];
        const borderPalette = ['#6366f1', '#10b981', '#f59e0b', '#ef4444', '#0ea5e9', '#64748b'];
        departmentChartInstance = new Chart(ctxDept, {
            type: 'bar',
            data: {
                labels: shortDeptNames,
                datasets: [{
                    label: 'Số bình luận liên quan',
                    data: deptValues,
                    backgroundColor: currentChartDeptNames.map((_, i) => bgPalette[i % bgPalette.length]),
                    borderColor: currentChartDeptNames.map((_, i) => borderPalette[i % borderPalette.length]),
                    borderWidth: 1.5,
                    borderRadius: 6,
                    maxBarThickness: 22
                }]
            },
            options: {
                indexAxis: 'y',
                responsive: true,
                maintainAspectRatio: false,
                animation: skipAnimation ? false : { duration: 350 },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: 'rgba(15, 23, 42, 0.9)',
                        padding: 10,
                        cornerRadius: 8,
                        callbacks: {
                            title: function(context) {
                                const idx = context[0].dataIndex;
                                return currentChartDeptNames[idx] || context[0].label;
                            },
                            label: function(context) {
                                return ` Ghi nhận: ${context.raw.toLocaleString()} bình luận`;
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        beginAtZero: true,
                        suggestedMax: maxDeptVal,
                        grid: { color: 'rgba(226, 232, 240, 0.6)' },
                        ticks: {
                            stepSize: maxDeptVal <= 10 ? 1 : undefined,
                            precision: 0,
                            font: { size: 11 }
                        }
                    },
                    y: {
                        grid: { display: false },
                        ticks: { font: { size: 11, weight: '600' } }
                    }
                },
                onClick: (evt, elements) => {
                    if (elements && elements.length > 0) {
                        const index = elements[0].index;
                        onDepartmentBarClicked(index);
                    }
                }
            }
        });
    }
}

function onSentimentSliceClicked(index) {
    // 0: Tích cực (Positive), 1: Trung tính (Neutral), 2: Tiêu cực (Negative)
    const sentMap = { 0: 'Positive', 1: 'Neutral', 2: 'Negative' };
    const labelMap = { Positive: 'Tích cực', Neutral: 'Trung tính', Negative: 'Tiêu cực' };
    const targetSentiment = sentMap[index] || 'ALL';

    const decisions = (currentDecisionsData && currentDecisionsData.decisions) || [];
    const matchingCount = (targetSentiment === 'ALL')
        ? decisions.length
        : decisions.filter(d => decisionMatchesSentiment(d, targetSentiment)).length;

    if (targetSentiment !== 'ALL' && matchingCount === 0) {
        showToast(`Không có đề xuất/bình luận nào thuộc nhóm ${labelMap[targetSentiment]}. Đang hiển thị toàn bộ ${decisions.length} quyết định.`, 'info');
        filterDecisionsBySentiment('ALL');
    } else {
        filterDecisionsBySentiment(targetSentiment);
        if (activeSentimentFilter === 'ALL') {
            showToast('Đang hiển thị toàn bộ đề xuất hành động cho nhà trường.', 'info');
        } else if (activeSentimentFilter === 'Negative') {
            showToast(`🔴 Đã lọc ${matchingCount} đề xuất thuộc nhóm bình luận Tiêu cực. Bấm lại lát cắt để hiển thị tất cả.`, 'warning');
        } else if (activeSentimentFilter === 'Positive') {
            showToast(`🔵 Đã lọc ${matchingCount} đề xuất thuộc nhóm bình luận Tích cực. Bấm lại lát cắt để hiển thị tất cả.`, 'info');
        } else if (activeSentimentFilter === 'Neutral') {
            showToast(`🟡 Đã lọc ${matchingCount} đề xuất thuộc nhóm bình luận Trung tính. Bấm lại lát cắt để hiển thị tất cả.`, 'info');
        }
    }

    const listEl = document.getElementById('dsDecisionsListContainer');
    if (listEl) {
        listEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
}

async function reanalyzeCurrentDecisionDataset() {
    const datasetId = currentDecisionDatasetId || document.getElementById('dsDatasetSelector')?.value;
    if (!datasetId) {
        showToast('Vui lòng chọn một bộ dữ liệu mạng xã hội trước khi phân tích lại.', 'warning');
        return;
    }
    const btn = document.getElementById('btnReanalyzeDecisionDataset');
    const origHtml = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang phân tích lại tất cả bình luận...';
    }
    try {
        const res = await fetch(`/api/v1/social/datasets/${datasetId}/analyze`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ force_reanalyze: true })
        });
        const json = await res.json().catch(() => ({}));
        if (!res.ok || json.status !== 'success') {
            throw new Error(json.message || `HTTP ${res.status}`);
        }
        delete decisionSupportCache[datasetId];
        delete decisionSupportCache[String(datasetId)];
        delete lastDecisionRenderSignature[datasetId];
        delete lastDecisionRenderSignature[String(datasetId)];
        invalidateSocialDatasetsCache();

        if (json.data && json.data.decision_support) {
            const freshDs = json.data.decision_support;
            freshDs.dataset_id = Number(datasetId);
            decisionSupportCache[datasetId] = freshDs;
            lastDecisionRenderSignature[datasetId] = JSON.stringify(freshDs);
            applyDecisionSupportPayload(datasetId, freshDs, { skipChartAnimation: false });
        } else {
            await loadDecisionSupportForDataset(datasetId, { forceRefresh: true });
        }
        if (typeof loadFileChatAvailableFiles === 'function') {
            loadFileChatAvailableFiles({ datasetId: Number(datasetId) });
        }
        showToast('✅ Đã phân tích lại toàn bộ bình luận (mới & cũ) và vẽ lại biểu đồ!', 'success');
    } catch (err) {
        showToast(`Lỗi khi phân tích lại dữ liệu: ${err.message}`, 'error');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = origHtml;
        }
    }
}

function onDepartmentBarClicked(index) {
    if (!currentChartDeptNames || !currentChartDeptNames[index]) return;
    const selectedDept = currentChartDeptNames[index];

    // Toggle: nếu bấm vào phòng ban đang chọn thì hủy lọc quay về ALL
    filterDecisionsByDept(selectedDept);

    if (activeDeptFilter === 'ALL') {
        showToast('🏛️ Đã bỏ lọc phòng ban, hiển thị toàn bộ đề xuất.', 'info');
    } else {
        showToast(`🏛️ Đã lọc danh sách đề xuất cho: ${selectedDept}. Bấm lại cột để hủy lọc.`, 'success');
    }

    const filterSelect = document.getElementById('dsDeptFilterSelect');
    const filterBar = filterSelect ? filterSelect.closest('.agent-card') : null;
    if (filterBar) {
        filterBar.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
}


/* --------------------------------------------------------------------------
   MODULE ĐIỀU PHỐI HÀNH ĐỘNG KHÉP KÍN (CLOSED-LOOP ACTION DISPATCH)
   -------------------------------------------------------------------------- */
const DEPT_DEFAULT_RECIPIENTS = {
    'Phòng Đào tạo - Khảo thí': 'PGS.TS Trưởng phòng Đào tạo & Khảo thí',
    'Phòng Công tác Sinh viên': 'ThS. Trưởng phòng Công tác Sinh viên',
    'Phòng Tài chính': 'ThS. Trưởng phòng Kế hoạch - Tài chính',
    'Phòng Quản lý dự án - Quản trị': 'Trưởng phòng Quản lý Dự án & CSVC',
    'Văn phòng trường (Tổ chức - Hành chính)': 'Chánh Văn phòng trường',
    'Trung tâm Tư vấn Tuyển sinh': 'Giám đốc Trung tâm Tư vấn Tuyển sinh',
    'Trung tâm Hợp tác Doanh nghiệp': 'Giám đốc Trung tâm Hợp tác Doanh nghiệp',
    'Trung tâm Tin học - Ngoại ngữ - Kỹ năng': 'Giám đốc Trung tâm TH-NN-KN',
    'Trung tâm Văn hóa - Nghệ thuật': 'Giám đốc Trung tâm Văn hóa - Nghệ thuật',
    'Trung tâm Y tế': 'Trưởng Trạm Y tế trường',
    'Trung tâm Giáo dục Chính trị - Quốc phòng': 'Giám đốc Trung tâm GDQP',
    'Văn phòng trường': 'Chánh Văn phòng trường',
    'Chung (Toàn trường)': 'Ban Giám hiệu & Văn phòng trường',
    'Chung': 'Ban Giám hiệu & Văn phòng trường'
};

const DEPT_CODE_PREFIX = {
    'Phòng Đào tạo - Khảo thí': 'DT',
    'Phòng Công tác Sinh viên': 'CTSV',
    'Phòng Tài chính': 'TC',
    'Phòng Quản lý dự án - Quản trị': 'CSVC',
    'Văn phòng trường (Tổ chức - Hành chính)': 'TCHC',
    'Trung tâm Tư vấn Tuyển sinh': 'TS',
    'Trung tâm Hợp tác Doanh nghiệp': 'HTDN',
    'Trung tâm Tin học - Ngoại ngữ - Kỹ năng': 'THNN',
    'Trung tâm Văn hóa - Nghệ thuật': 'VHNT',
    'Trung tâm Y tế': 'YT',
    'Trung tâm Giáo dục Chính trị - Quốc phòng': 'QPAN',
    'Văn phòng trường': 'VP',
    'Chung (Toàn trường)': 'BGH',
    'Chung': 'BGH'
};

function openDispatchTicketModal(recId, decisionIndex) {
    if (!currentDecisionsData || !currentDecisionsData.decisions) {
        showToast('Chưa có dữ liệu quyết định để phát lệnh.', 'warning');
        return;
    }

    const decision = currentDecisionsData.decisions.find(d => String(d.recommendation_id) === String(recId))
        || currentDecisionsData.decisions[decisionIndex];
    if (!decision) {
        showToast('Không tìm thấy thông tin quyết định.', 'warning');
        return;
    }

    const modal = document.getElementById('dispatchTicketModal');
    if (!modal) return;

    const deptSelect = document.getElementById('dispatchDeptSelect');
    const rawDept = decision.target_department || 'Phòng Đào tạo - Khảo thí';
    let selectedDept = rawDept;
    if (deptSelect) {
        const hasOption = Array.from(deptSelect.options).some(opt => opt.value === rawDept);
        selectedDept = hasOption ? rawDept : 'Chung';
        deptSelect.value = selectedDept;
    }

    const prefix = DEPT_CODE_PREFIX[selectedDept] || 'GEN';
    const year = new Date().getFullYear();
    const autoTicketCode = `TCK-${prefix}-${year}-${String(recId).padStart(3, '0')}`;

    document.getElementById('dispatchRecId').value = recId;
    document.getElementById('dispatchTicketCode').value = autoTicketCode;
    document.getElementById('dispatchRecipientInput').value = DEPT_DEFAULT_RECIPIENTS[selectedDept] || 'Trưởng đơn vị phụ trách';
    document.getElementById('dispatchTaskTitle').innerText = decision.title || 'Nhiệm vụ điều phối';
    document.getElementById('dispatchTaskRationale').innerText = decision.rationale || 'Căn cứ theo phản ánh của người học.';

    // Bằng chứng thật từ file
    const citations = Array.isArray(decision.evidence_citations) ? decision.evidence_citations : [];
    const primarySnippet = (citations.length > 0 && citations[0].snippet) ? citations[0].snippet : (decision.rationale || '');
    const evidInput = document.getElementById('dispatchEvidenceSnippetInput');
    if (evidInput) evidInput.value = primarySnippet;

    const citContainer = document.getElementById('dispatchCitationsContainer');
    if (citContainer) {
        if (citations.length === 0) {
            citContainer.innerHTML = '<span style="color:#64748b;">(Căn cứ theo tổng hợp chỉ số dư luận chung từ file dữ liệu)</span>';
        } else {
            citContainer.innerHTML = citations.map(c => `
                <div style="background:#f1f5f9;border-left:3px solid #6366f1;padding:6px 10px;border-radius:4px;">
                    <strong>[${c.item_type === 'comment' ? 'Bình luận' : 'Bài viết'} #${c.item_id || '--'}]:</strong>
                    <em>"${escapeHtml(c.snippet || '')}"</em>
                </div>
            `).join('');
        }
    }

    // Kế hoạch hành động
    const proposals = Array.isArray(decision.proposals) ? decision.proposals : [];
    const propContainer = document.getElementById('dispatchProposalsContainer');
    if (propContainer) {
        if (proposals.length === 0) {
            propContainer.innerHTML = '<span>Tiếp nhận và lập kế hoạch rà soát giải quyết.</span>';
        } else {
            propContainer.innerHTML = `<ul style="margin:0;padding-left:18px;">${proposals.map(p => `<li>${escapeHtml(p)}</li>`).join('')}</ul>`;
        }
    }

    // Nội dung tham mưu gửi sang Kiểm duyệt Hành động AI
    const draftInput = document.getElementById('dispatchDraftSummaryInput');
    if (draftInput) {
        const draftContent = (decision.draft_response && decision.draft_response.content)
            ? decision.draft_response.content
            : (proposals.length > 0 ? proposals.join(' ') : (decision.rationale || ''));
        draftInput.value = draftContent;
    }

    document.getElementById('dispatchNotesInput').value = '';
    modal.classList.add('open');
}

function onDispatchDeptChanged(dept) {
    const recInput = document.getElementById('dispatchRecipientInput');
    if (recInput) {
        recInput.value = DEPT_DEFAULT_RECIPIENTS[dept] || 'Trưởng đơn vị phụ trách';
    }

    const recId = document.getElementById('dispatchRecId').value || '1';
    const prefix = DEPT_CODE_PREFIX[dept] || 'GEN';
    const year = new Date().getFullYear();
    document.getElementById('dispatchTicketCode').value = `TCK-${prefix}-${year}-${String(recId).padStart(3, '0')}`;
}

async function submitDispatchTicket() {
    const recId = document.getElementById('dispatchRecId').value;
    const ticketCode = document.getElementById('dispatchTicketCode').value;
    const dept = (document.getElementById('dispatchDeptSelect').value || '').trim();
    const recipient = document.getElementById('dispatchRecipientInput').value;
    const notes = document.getElementById('dispatchNotesInput').value;
    const sla = document.getElementById('dispatchSlaSelect').value;
    const evidenceSnippet = (document.getElementById('dispatchEvidenceSnippetInput') || {}).value || '';
    const draftSummary = (document.getElementById('dispatchDraftSummaryInput') || {}).value || '';

    if (!recId) {
        showToast('Thiếu mã định danh khuyến nghị.', 'warning');
        return;
    }
    if (!dept) {
        showToast('Vui lòng chọn Đơn vị tiếp nhận xử lý trước khi phát lệnh.', 'warning');
        return;
    }

    try {
        const fullNotes = `[Hạn xử lý SLA: ${sla}] ${notes}`.trim();
        const res = await fetch(`/api/v1/social/recommendations/${recId}/dispatch`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                department: dept,
                recipient: recipient,
                ticket_code: ticketCode,
                notes: fullNotes,
                sla: sla,
                evidence_snippet: evidenceSnippet,
                draft_summary: draftSummary
            })
        });

        const data = await res.json();
        if (data.status === 'success') {
            closeModal('dispatchTicketModal');
            showToast(`🚀 ${data.message}`, 'success');
            lastApprovalsRenderSignature = null;
            if (currentDecisionDatasetId) {
                await loadDecisionSupportForDataset(currentDecisionDatasetId, { forceRefresh: true, silent: true });
            }
            loadDashboardStats();
        } else {
            showToast(`Lỗi: ${data.message || 'Không thể phát lệnh điều phối.'}`, 'danger');
        }
    } catch (e) {
        console.error('Lỗi dispatch ticket:', e);
        showToast(`Không thể kết nối đến máy chủ: ${e.message}`, 'danger');
    }
}


/* --------------------------------------------------------------------------
   MODULE AI PLAYGROUND (LIVE INFERENCE SANDBOX) & TÌM KIẾM NHANH
   -------------------------------------------------------------------------- */
function onDecisionSearchInput(query) {
    activeSearchKeyword = (query || '').toLowerCase().trim();
    renderDecisionCardsFiltered();
}

function openAiPlaygroundModal() {
    const modal = document.getElementById('aiPlaygroundModal');
    if (!modal) return;
    modal.classList.add('open');
}

function setPlaygroundSample(idx) {
    const samples = {
        1: 'Trường thu học phí tăng 15% mà điều hòa phòng B302 hỏng 2 tuần không ai sửa, mạng wifi cùi bắp lag không học nổi!',
        2: 'Cổng đăng ký tín chỉ dkmh hôm nay sập liên tục, đến hạn nộp học phí mà ngân hàng báo lỗi không gạch nợ được, đề nghị phòng đào tạo và tài chính hỗ trợ gấp!',
        3: 'Thầy Hùng dạy môn Công nghệ phần mềm rất nhiệt huyết và tận tâm, câu lạc bộ IT trường tổ chức sự kiện workshop xịn xò quá!'
    };
    const input = document.getElementById('playgroundTextInput');
    if (input && samples[idx]) {
        input.value = samples[idx];
    }
}

async function executeLivePlayground() {
    const textInput = document.getElementById('playgroundTextInput');
    if (!textInput || !textInput.value.trim()) {
        showToast('Vui lòng nhập nội dung ý kiến phản ánh để AI thẩm định.', 'warning');
        return;
    }

    const text = textInput.value.trim();
    const btn = document.getElementById('btnRunPlayground');
    const resultArea = document.getElementById('playgroundResultArea');

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> AI Agent đang suy diễn đa tầng...';
    }

    try {
        const res = await fetch('/api/v1/social/playground/analyze', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({text: text})
        });

        const data = await res.json();
        if (data.status === 'success' && data.data) {
            const d = data.data;

            // 1. Cảm xúc & Confidence
            const sentEl = document.getElementById('pgSentimentLabel');
            let sentColor = '#059669';
            if (d.sentiment === 'Negative') sentColor = '#dc2626';
            else if (d.sentiment === 'Neutral') sentColor = '#d97706';

            if (sentEl) {
                sentEl.innerText = d.sentiment_label_vi || d.sentiment;
                sentEl.style.color = sentColor;
            }

            const confEl = document.getElementById('pgConfidenceVal');
            if (confEl) confEl.innerText = `${d.confidence_percent}%`;

            const reasonEl = document.getElementById('pgConfidenceReason');
            if (reasonEl) reasonEl.innerText = d.confidence_reason || '';

            // 2. Phòng ban & SLA
            const deptEl = document.getElementById('pgPrimaryDept');
            if (deptEl) deptEl.innerText = d.primary_department || 'Văn phòng trường';

            const headEl = document.getElementById('pgDeptHead');
            if (headEl) headEl.innerText = d.department_head || 'Trưởng đơn vị';

            const slaEl = document.getElementById('pgSlaVal');
            if (slaEl) slaEl.innerText = d.recommended_sla || '3 ngày làm việc';

            // 3. Đa chủ đề
            const topicsContainer = document.getElementById('pgTopicsBars');
            if (topicsContainer) {
                const topicsList = d.topics_breakdown || [];
                topicsContainer.innerHTML = topicsList.map(t => `
                    <div>
                        <div style="display:flex;justify-content:space-between;font-size:0.75rem;margin-bottom:2px;">
                            <strong>${escapeHtml(t.topic)}</strong>
                            <span>${t.percent}% trọng số</span>
                        </div>
                        <div style="height:6px;background:#e2e8f0;border-radius:3px;overflow:hidden;">
                            <div style="width:${t.percent}%;height:100%;background:linear-gradient(90deg, #6366f1, #8b5cf6);border-radius:3px;"></div>
                        </div>
                    </div>
                `).join('');
            }

            // 4. Đề xuất hành động
            const actEl = document.getElementById('pgSuggestedAction');
            if (actEl) actEl.innerText = d.suggested_action || '';

            const ticketEl = document.getElementById('pgTicketCode');
            if (ticketEl) ticketEl.innerText = `#${d.ticket_code || 'TCK-2026-001'}`;

            const kwEl = document.getElementById('pgKeywords');
            if (kwEl) {
                const kws = d.extracted_keywords || [];
                kwEl.innerText = kws.length > 0 ? kws.join(', ') : 'Không có từ khóa nổi bật';
            }

            // 5. Cảnh báo rủi ro khủng hoảng (Crisis Risk Radar)
            const crisis = d.crisis_risk;
            if (crisis) {
                const lvlEl = document.getElementById('pgCrisisLevelVi');
                if (lvlEl) {
                    lvlEl.innerText = crisis.level_vi || '--';
                    lvlEl.style.color = (crisis.level === 'CRITICAL') ? '#b91c1c' : ((crisis.level === 'WARNING') ? '#b45309' : '#047857');
                }
                const scoreEl = document.getElementById('pgCrisisScore');
                if (scoreEl) scoreEl.innerText = `${crisis.score || 0}/100`;

                const chanEl = document.getElementById('pgCrisisChannel');
                if (chanEl) chanEl.innerHTML = `<strong>Kênh phản ứng đề xuất:</strong> ${escapeHtml(crisis.channel || '')}`;
            }

            // 6. Gợi ý phản hồi mẫu mực (Human-in-the-Loop Auto Draft Reply)
            const draft = d.draft_response;
            if (draft) {
                const toneEl = document.getElementById('pgDraftTone');
                if (toneEl) toneEl.innerText = draft.tone || 'Lắng nghe & cầu thị';

                const draftContentEl = document.getElementById('pgDraftContent');
                if (draftContentEl) draftContentEl.innerText = draft.content || '';
            }

            if (resultArea) {
                resultArea.style.display = 'block';
                resultArea.scrollIntoView({behavior: 'smooth', block: 'nearest'});
            }
            showToast('⚡ AI Agent đã hoàn tất suy diễn & định tuyến trong 0.28s!', 'success');
        } else {
            showToast(`Lỗi phân tích: ${data.message || 'Không thể thực hiện'}`, 'danger');
        }
    } catch (e) {
        console.error('Playground Error:', e);
        showToast(`Không thể kết nối máy chủ: ${e.message}`, 'danger');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="fas fa-bolt"></i> Thực Thi Suy Diễn Tức Thì';
        }
    }
}

function copyPlaygroundDraftReply() {
    const contentEl = document.getElementById('pgDraftContent');
    if (contentEl && contentEl.innerText) {
        navigator.clipboard.writeText(contentEl.innerText).then(() => {
            showToast('Đã sao chép phản hồi mẫu mực của AI vào clipboard!', 'success');
        }).catch(() => {
            showToast('Vui lòng bôi đen và copy thủ công.', 'warning');
        });
    }
}

/* --------------------------------------------------------------------------
   LIVE SOURCE CONNECTORS: TỰ ĐỘNG KÉO DỮ LIỆU QUA LINK / TỪ KHÓA (0 VNĐ)
   -------------------------------------------------------------------------- */
function switchIngestionMode(mode) {
    const fileBtn = document.getElementById('btnIngestModeFile');
    const liveBtn = document.getElementById('btnIngestModeLive');
    const fbBtn = document.getElementById('btnIngestModeFbPage');
    const fileBox = document.getElementById('ingestModeFileContainer');
    const liveBox = document.getElementById('ingestModeLiveContainer');
    const fbBox = document.getElementById('ingestModeFbPageContainer');
    if (!fileBox || !liveBox) return;

    const isLive = (mode === 'live');
    const isFbPage = (mode === 'fb-page');
    const isFile = (!isLive && !isFbPage);

    fileBox.style.display = isFile ? 'block' : 'none';
    liveBox.style.display = isLive ? 'block' : 'none';
    if (fbBox) fbBox.style.display = isFbPage ? 'block' : 'none';

    if (fileBtn) {
        fileBtn.classList.toggle('btn-agent-primary', isFile);
        fileBtn.classList.toggle('btn-agent-secondary', !isFile);
    }
    if (liveBtn) {
        liveBtn.classList.toggle('btn-agent-primary', isLive);
        liveBtn.classList.toggle('btn-agent-secondary', !isLive);
    }
    if (fbBtn) {
        fbBtn.classList.toggle('btn-agent-primary', isFbPage);
        fbBtn.classList.toggle('btn-agent-secondary', !isFbPage);
    }

    if (isLive) {
        onLivePlatformChanged();
        loadLiveSources();
    } else if (isFbPage) {
        loadFacebookPageCommandCenter();
    }
}

/* ========================================================================== */
/* TRUNG TÂM VẬN HÀNH FACEBOOK FANPAGE CHÍNH CHỦ (OWNED-CHANNEL AI AGENT)     */
/* ========================================================================== */

async function loadFacebookPageCommandCenter() {
    const badge = document.getElementById('fbAgentConnBadge');
    const infoEl = document.getElementById('fbAgentPageInfoText');
    const chkAuto = document.getElementById('chkFbAutoReplyLevel1');
    const pageIdInput = document.getElementById('fbCenterPageId');
    const appIdInput = document.getElementById('fbCenterAppId');
    const tokenInput = document.getElementById('fbCenterPageToken');
    const secretInput = document.getElementById('fbCenterAppSecret');
    const tokenSavedBadge = document.getElementById('fbTokenSavedBadge');
    const secretSavedBadge = document.getElementById('fbAppSecretSavedBadge');
    const persistBanner = document.getElementById('fbPersistenceInfoBanner');
    const verifyText = document.getElementById('fbWebhookVerifyText');
    const urlText = document.getElementById('fbWebhookUrlText');

    try {
        const res = await fetch('/api/v1/social/facebook/status');
        const json = await res.json();
        if (json.status !== 'success' || !json.data) return;
        const d = json.data;

        if (badge) {
            if (d.connected) {
                badge.innerHTML = '<i class="fas fa-circle-check"></i> Đã kết nối Graph API v21.0';
                badge.style.background = '#dcfce7';
                badge.style.color = '#166534';
            } else {
                badge.innerHTML = '<i class="fas fa-triangle-exclamation"></i> Chưa cấu hình Page Token';
                badge.style.background = '#fef3c7';
                badge.style.color = '#92400e';
            }
        }
        if (infoEl) {
            const st = d.stats || {};
            infoEl.innerHTML = d.connected
                ? `Fanpage: <strong>${escapeHtml(d.page_name || d.page_id || 'Đã kết nối')}</strong> • Đã đăng: <strong>${st.facebook_published || 0}</strong> • Auto Cấp 1: <strong>${st.auto_level1_published || 0}</strong>`
                : 'Fanpage: <strong>Chưa cấu hình</strong> (bấm <em>Cấu hình Token &amp; Webhook</em> để kết nối)';
        }
        if (chkAuto) chkAuto.checked = Boolean(d.auto_reply_level1_enabled);
        if (pageIdInput && d.page_id && !pageIdInput.value) pageIdInput.value = d.page_id;
        if (appIdInput && d.app_id && !appIdInput.value) appIdInput.value = d.app_id;

        if (tokenInput) {
            if (d.has_page_token) {
                const masked = d.page_token_masked || '••••••••';
                tokenInput.placeholder = `Đã lưu bảo mật (${masked}) — để trống nếu giữ nguyên`;
                tokenInput.style.background = '#f0fdf4';
                tokenInput.style.borderColor = '#86efac';
            } else {
                tokenInput.placeholder = 'Dán Page Access Token từ Graph API Explorer...';
                tokenInput.style.background = '';
                tokenInput.style.borderColor = '';
            }
        }
        if (tokenSavedBadge) {
            if (d.has_page_token) {
                tokenSavedBadge.style.display = 'inline-block';
                tokenSavedBadge.innerHTML = `<i class="fas fa-lock"></i> Đã lưu (${escapeHtml(d.page_token_masked || '••••')})`;
            } else {
                tokenSavedBadge.style.display = 'none';
            }
        }

        if (secretInput) {
            if (d.has_app_secret) {
                secretInput.placeholder = 'Đã lưu bảo mật trên máy chủ — để trống nếu giữ nguyên';
                secretInput.style.background = '#f0fdf4';
                secretInput.style.borderColor = '#86efac';
            } else {
                secretInput.placeholder = 'Dùng kiểm tra chữ ký X-Hub-Signature-256';
                secretInput.style.background = '';
                secretInput.style.borderColor = '';
            }
        }
        if (secretSavedBadge) {
            if (d.has_app_secret) {
                secretSavedBadge.style.display = 'inline-block';
                secretSavedBadge.innerHTML = '<i class="fas fa-lock"></i> Đã lưu';
            } else {
                secretSavedBadge.style.display = 'none';
            }
        }

        if (persistBanner) {
            const isPermanent = d.token_scope === 'permanent_page_token';
            const isLongLived = d.token_scope === 'long_lived_token';
            const updatedPart = d.token_updated_at ? ` • Cập nhật: <strong>${escapeHtml(d.token_updated_at)}</strong>` : '';
            if (d.has_page_token && (isPermanent || isLongLived)) {
                persistBanner.style.background = '#f0fdf4';
                persistBanner.style.borderColor = '#bbf7d0';
                persistBanner.style.color = '#166534';
                persistBanner.innerHTML = `
                    <i class="fas fa-shield-check"></i>
                    <strong>Đã lưu bền lâu trong SQL Server (<code>SystemConfigs</code>)</strong> (${isPermanent ? 'Permanent Page Token — không hết hạn' : 'Long-Lived Token'}${updatedPart}).
                    Không bị mất khi tắt đồ án hay bấm <strong>Dọn dẹp dữ liệu</strong>. Ô Token cố tình ẩn mã gốc để bảo mật — để trống nếu giữ nguyên.
                `;
            } else if (d.has_page_token) {
                persistBanner.style.background = '#fffbeb';
                persistBanner.style.borderColor = '#fde68a';
                persistBanner.style.color = '#92400e';
                persistBanner.innerHTML = `
                    <i class="fas fa-database"></i>
                    <strong>Token đang được lưu an toàn trong SQL Server (<code>SystemConfigs</code>)</strong> (${escapeHtml(d.page_token_masked || '••••')}${updatedPart}) — <strong>không bị mất khi tắt đồ án hay bấm "Dọn dẹp dữ liệu"</strong> (ô trên cố tình để trống để không lộ mã gốc).
                    <br><i class="fas fa-clock" style="margin-top:4px;"></i>
                    <em>Lưu ý hạn dùng từ Meta:</em> Token lấy trực tiếp từ Graph API Explorer chỉ sống khoảng <strong>1–2 giờ</strong> trên máy chủ Facebook. Để dùng vĩnh viễn không cần dán lại, hãy điền thêm <strong>META APP ID</strong> + <strong>META APP SECRET</strong> rồi bấm <strong>Đổi Long-Lived Token</strong>.
                `;
            } else {
                persistBanner.style.background = '#ffffff';
                persistBanner.style.borderColor = '#dbeafe';
                persistBanner.style.color = '#1e40af';
                persistBanner.innerHTML = `
                    <i class="fas fa-database" style="color:#2563eb;"></i>
                    Cấu hình Facebook được lưu bền vững trong bảng <code>SystemConfigs</code> (SQL Server) — <strong>không bị mất khi tắt máy chủ hay bấm "Dọn dẹp dữ liệu"</strong>.
                `;
            }
        }

        if (verifyText && d.webhook_verify_token) verifyText.textContent = d.webhook_verify_token;
        if (urlText) urlText.textContent = `${window.location.origin}${d.webhook_path || '/api/v1/social/webhooks/facebook'}`;
    } catch (err) {
        console.error('Lỗi tải trạng thái Facebook Fanpage Agent:', err);
    }
}

function toggleFbAdminConfigPanel() {
    const panel = document.getElementById('fbAdminConfigPanel');
    if (!panel) return;
    const willOpen = (panel.style.display === 'none' || !panel.style.display);
    panel.style.display = willOpen ? 'block' : 'none';
    if (willOpen) {
        loadFacebookPageCommandCenter();
    }
}

async function saveFacebookCenterConfig() {
    const page_access_token = document.getElementById('fbCenterPageToken')?.value?.trim() || '';
    const page_id = document.getElementById('fbCenterPageId')?.value?.trim() || '';
    const app_id = document.getElementById('fbCenterAppId')?.value?.trim() || '';
    const app_secret = document.getElementById('fbCenterAppSecret')?.value?.trim() || '';

    if (!page_access_token && !page_id && !app_id && !app_secret) {
        showToast('Vui lòng nhập ít nhất 1 thông số cấu hình Facebook.', 'warning');
        return;
    }
    try {
        const res = await fetch('/api/v1/social/facebook/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ page_access_token, page_id, app_id, app_secret })
        });
        const data = await res.json();
        if (data.status === 'success') {
            showToast(data.message || 'Đã lưu cấu hình Facebook!', 'success');
            if (document.getElementById('fbCenterPageToken')) document.getElementById('fbCenterPageToken').value = '';
            if (document.getElementById('fbCenterAppSecret')) document.getElementById('fbCenterAppSecret').value = '';
            loadFacebookPageCommandCenter();
        } else {
            showToast(data.message || 'Lỗi lưu cấu hình Facebook.', 'error');
        }
    } catch (err) {
        showToast('Lỗi kết nối máy chủ khi lưu cấu hình Facebook.', 'error');
    }
}

async function testFacebookCenterConnection() {
    const page_access_token = document.getElementById('fbCenterPageToken')?.value?.trim() || null;
    const page_id = document.getElementById('fbCenterPageId')?.value?.trim() || null;
    try {
        const res = await fetch('/api/v1/social/facebook/test-connection', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ page_access_token, page_id })
        });
        const data = await res.json();
        if (data.status === 'success') {
            showToast(data.message || 'Kết nối Facebook Fanpage thành công!', 'success');
            loadFacebookPageCommandCenter();
        } else {
            showToast(data.message || 'Kiểm tra kết nối thất bại.', 'error');
        }
    } catch (err) {
        showToast('Không thể kiểm tra kết nối Facebook.', 'error');
    }
}

async function exchangeFacebookLongLivedToken() {
    const short_lived_token = document.getElementById('fbCenterPageToken')?.value?.trim() || null;
    const app_id = document.getElementById('fbCenterAppId')?.value?.trim() || null;
    const app_secret = document.getElementById('fbCenterAppSecret')?.value?.trim() || null;
    const page_id = document.getElementById('fbCenterPageId')?.value?.trim() || null;
    try {
        const res = await fetch('/api/v1/social/facebook/exchange-token', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ short_lived_token, app_id, app_secret, page_id })
        });
        const data = await res.json();
        if (data.status === 'success') {
            showToast(data.message || 'Đã nâng cấp Long-Lived Token thành công!', 'success');
            if (document.getElementById('fbCenterPageToken')) document.getElementById('fbCenterPageToken').value = '';
            if (document.getElementById('fbCenterAppSecret')) document.getElementById('fbCenterAppSecret').value = '';
            loadFacebookPageCommandCenter();
        } else {
            showToast(data.message || 'Không thể đổi Long-Lived Token.', 'error');
        }
    } catch (err) {
        showToast('Lỗi kết nối khi đổi Long-Lived Token.', 'error');
    }
}

async function toggleFbAutoReplyLevel1(enabled) {
    try {
        const res = await fetch('/api/v1/social/facebook/auto-reply-policy', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ enabled: Boolean(enabled) })
        });
        const data = await res.json();
        if (data.status === 'success') {
            showToast(data.message || 'Đã cập nhật chính sách tự động trả lời.', 'success');
        } else {
            showToast(data.message || 'Không thể thay đổi chính sách.', 'error');
            const chk = document.getElementById('chkFbAutoReplyLevel1');
            if (chk) chk.checked = !enabled;
        }
    } catch (err) {
        showToast('Lỗi kết nối khi cập nhật chính sách Auto-Reply.', 'error');
    }
}

async function runFacebookDirectSync() {
    const btn = document.getElementById('btnRunFbDirectSync');
    const resultBox = document.getElementById('fbSyncResultBox');
    const origHtml = btn ? btn.innerHTML : '';

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang quét Fanpage & phân tầng 3 cấp...';
    }
    if (resultBox) {
        resultBox.style.display = 'block';
        resultBox.innerHTML = '<div style="padding:18px;text-align:center;color:#475569;"><i class="fas fa-spinner fa-spin"></i> Đang đồng bộ trực tiếp bài viết &amp; bình luận từ Meta Graph API v21.0...</div>';
    }

    try {
        const res = await fetch('/api/v1/social/facebook/sync', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ max_items: 50, dry_run: false })
        });
        const json = await res.json();
        if (json.status !== 'success' || !json.data) {
            throw new Error(json.message || 'Không thể đồng bộ Fanpage Facebook.');
        }

        const d = json.data;
        const autoSum = d.autonomy_summary || {};
        const counts = autoSum.counts || {};
        const l1 = autoSum.level1_green || [];
        const l2 = autoSum.level2_yellow || [];
        const l3 = autoSum.level3_red || [];
        const autoReplied = autoSum.auto_replied || [];
        const autoRepliedMap = {};
        autoReplied.forEach(a => { autoRepliedMap[String(a.comment_id)] = a; });

        const totalPosts = (d.total_posts !== undefined ? d.total_posts : (d.posts_count || 0));
        const totalComments = (d.total_comments !== undefined ? d.total_comments : (d.comments_count || (l1.length + l2.length + l3.length)));

        showToast(
            `Đồng bộ thành công Dataset #${d.dataset_id}: ${totalPosts} bài viết, ${totalComments} bình luận (Auto Cấp 1: ${counts.auto_replied || 0}).`,
            'success'
        );

        window._fbSyncCommentMap = {};
        [...l1, ...l2, ...l3].forEach(it => {
            if (it.external_comment_id) {
                window._fbSyncCommentMap[String(it.external_comment_id)] = it;
            }
        });

        const renderList = (items, tierType) => {
            if (!items.length) {
                return '<div style="font-size:0.78rem;color:#94a3b8;font-style:italic;padding:6px 0;">Không ghi nhận bình luận nào ở cấp độ này.</div>';
            }
            return items.slice(0, 8).map(it => {
                const ar = autoRepliedMap[String(it.comment_id)];
                const extCidEsc = escapeHtml(it.external_comment_id || '');
                let actionHtml = '';
                if (tierType === 'L1') {
                    actionHtml = ar
                        ? `<span class="status-badge" style="background:#dcfce7;color:#166534;font-size:0.7rem;"><i class="fas fa-robot"></i> Đã tự trả lời</span>`
                        : `<span style="font-size:0.72rem;color:#64748b;">Chờ bật Auto hoặc trả lời tay</span>`;
                } else if (tierType === 'L2') {
                    actionHtml = `<button type="button" class="btn-agent btn-agent-secondary btn-agent-sm" onclick="openFacebookDatasetInDecisionSupport(${Number(d.dataset_id) || 0})" style="font-size:0.7rem;padding:3px 8px;">Mở Điều phối 4 mắt</button>`;
                } else {
                    actionHtml = `<button type="button" class="btn-agent btn-agent-danger btn-agent-sm" onclick="openHideFacebookCommentModal('${extCidEsc}', this)" style="font-size:0.7rem;padding:3px 8px;"><i class="fas fa-eye-slash"></i> Ẩn bình luận FB</button>`;
                }
                return `
                    <div style="padding:8px 10px;background:#fff;border:1px solid #e2e8f0;border-radius:6px;margin-bottom:6px;font-size:0.79rem;">
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;">
                            <strong>${escapeHtml(it.author_name || 'Người dùng Facebook')}</strong>
                            <span style="font-size:0.7rem;color:#475569;">${escapeHtml(it.topic || 'Khác')} • ${escapeHtml(it.sentiment || '')}</span>
                        </div>
                        <div style="color:#1e293b;margin:4px 0;line-height:1.4;">"${escapeHtml(it.comment_text || '')}"</div>
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-top:4px;">
                            <span style="font-size:0.7rem;color:#64748b;">ID: <code>${extCidEsc || '--'}</code></span>
                            ${actionHtml}
                        </div>
                    </div>
                `;
            }).join('');
        };

        if (resultBox) {
            resultBox.innerHTML = `
                <div style="padding:14px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:10px;">
                    <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:12px;">
                        <div style="font-size:0.86rem;font-weight:800;color:#0f172a;">
                            <i class="fas fa-check-circle" style="color:#16a34a;"></i>
                            Kết quả đồng bộ Fanpage — Dataset #${d.dataset_id} (${totalPosts} bài viết • ${totalComments} bình luận)
                        </div>
                        <button type="button" class="btn-agent btn-agent-primary btn-agent-sm" onclick="openFacebookDatasetInDecisionSupport(${Number(d.dataset_id) || 0})">
                            <i class="fas fa-brain"></i> Xem Quyết định &amp; Điều phối AI
                        </button>
                    </div>
                    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;">
                        <div style="padding:10px;background:#f0fdf4;border:1px solid #bbf7d0;border-radius:8px;">
                            <div style="font-size:0.76rem;font-weight:800;color:#166534;margin-bottom:8px;">🟢 CẤP 1 - XANH (${counts.level1_green || 0}) • Đã tự trả lời: ${counts.auto_replied || 0}</div>
                            ${renderList(l1, 'L1')}
                        </div>
                        <div style="padding:10px;background:#fffbeb;border:1px solid #fde68a;border-radius:8px;">
                            <div style="font-size:0.76rem;font-weight:800;color:#92400e;margin-bottom:8px;">🟡 CẤP 2 - VÀNG (${counts.level2_yellow || 0}) • Chờ duyệt 4 mắt</div>
                            ${renderList(l2, 'L2')}
                        </div>
                        <div style="padding:10px;background:#fef2f2;border:1px solid #fecaca;border-radius:8px;">
                            <div style="font-size:0.76rem;font-weight:800;color:#991b1b;margin-bottom:8px;">🔴 CẤP 3 - ĐỎ (${counts.level3_red || 0}) • Lá chắn Khủng hoảng</div>
                            ${renderList(l3, 'L3')}
                        </div>
                    </div>
                </div>
            `;
        }

        invalidateSocialDatasetsCache();
        if (d.dataset_id) {
            currentDecisionDatasetId = Number(d.dataset_id);
            if (typeof decisionSupportCache === 'object' && decisionSupportCache) {
                delete decisionSupportCache[d.dataset_id];
                delete decisionSupportCache[String(d.dataset_id)];
            }
            if (typeof lastDecisionRenderSignature === 'object' && lastDecisionRenderSignature) {
                delete lastDecisionRenderSignature[d.dataset_id];
                delete lastDecisionRenderSignature[String(d.dataset_id)];
            }
        }
        loadFacebookPageCommandCenter();
        if (typeof loadDashboardStats === 'function') loadDashboardStats();
        if (typeof loadFileChatAvailableFiles === 'function') {
            loadFileChatAvailableFiles(d.dataset_id ? { datasetId: Number(d.dataset_id) } : null);
        }
    } catch (err) {
        showToast(err.message || 'Lỗi đồng bộ Facebook Fanpage.', 'error');
        if (resultBox) {
            resultBox.innerHTML = `<div class="alert-card alert-warning" style="margin:0;"><i class="fas fa-triangle-exclamation alert-icon"></i><div class="alert-content"><div class="alert-title">Chưa thể đồng bộ Fanpage</div><div class="alert-desc">${escapeHtml(err.message || '')}</div></div></div>`;
        }
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = origHtml;
        }
    }
}

function openFacebookDatasetInDecisionSupport(datasetId) {
    if (datasetId) {
        currentDecisionDatasetId = Number(datasetId);
        if (typeof decisionSupportCache === 'object' && decisionSupportCache) {
            delete decisionSupportCache[datasetId];
            delete decisionSupportCache[String(datasetId)];
        }
        if (typeof lastDecisionRenderSignature === 'object' && lastDecisionRenderSignature) {
            delete lastDecisionRenderSignature[datasetId];
            delete lastDecisionRenderSignature[String(datasetId)];
        }
    }
    invalidateSocialDatasetsCache();
    switchTab('decision-support');
}

let activeFbHideContext = { externalCommentId: '', author: '', text: '', triggerBtn: null };

function openHideFacebookCommentModal(externalCommentId, triggerBtn = null) {
    if (!externalCommentId) return;
    const item = (window._fbSyncCommentMap && window._fbSyncCommentMap[String(externalCommentId)]) || {};
    activeFbHideContext = {
        externalCommentId: String(externalCommentId),
        author: item.author_name || 'Người dùng Facebook',
        text: item.comment_text || '(Bình luận đã gắn cờ Cấp 3 - Đỏ)',
        topic: item.topic || 'Khủng hoảng',
        triggerBtn: triggerBtn
    };

    document.getElementById('fbHideTargetCommentId').value = activeFbHideContext.externalCommentId;
    document.getElementById('fbHideAuthorName').textContent = activeFbHideContext.author;
    document.getElementById('fbHideTopicBadge').textContent = `${activeFbHideContext.topic} • Cấp 3 - Đỏ`;
    document.getElementById('fbHideCommentPreview').textContent = `"${activeFbHideContext.text}"`;
    document.getElementById('fbHideCommentIdDisplay').textContent = activeFbHideContext.externalCommentId;

    // Đặt lại về giao diện Xác nhận
    const header = document.getElementById('fbHideModalHeader');
    const title = document.getElementById('fbHideModalTitle');
    if (header) header.style.background = 'linear-gradient(135deg,#dc2626 0%,#991b1b 100%)';
    if (title) title.innerHTML = '<i class="fas fa-shield-halved" style="color:#fecaca;"></i> Lá Chắn Khủng Hoảng Cấp 3 — Ẩn Bình Luận Facebook';
    document.getElementById('fbHideConfirmView').style.display = 'block';
    document.getElementById('fbHideConfirmFooter').style.display = 'flex';
    document.getElementById('fbHideSuccessView').style.display = 'none';
    document.getElementById('fbHideSuccessFooter').style.display = 'none';

    openModal('fbHideCommentModal');
}

async function confirmHideFacebookComment() {
    const externalCommentId = document.getElementById('fbHideTargetCommentId')?.value?.trim();
    const reason = document.getElementById('fbHideReasonInput')?.value?.trim() || 'Lá chắn khủng hoảng Cấp 3 từ Dashboard';
    const confirmBtn = document.getElementById('btnConfirmFbHideComment');
    if (!externalCommentId) return;

    const origConfirmHtml = confirmBtn ? confirmBtn.innerHTML : '';
    if (confirmBtn) {
        confirmBtn.disabled = true;
        confirmBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang ẩn trên Facebook...';
    }

    try {
        const res = await fetch(`/api/v1/social/facebook/comments/${encodeURIComponent(externalCommentId)}/hide`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ is_hidden: true, reason: reason })
        });
        const data = await res.json();
        if (data.status !== 'success') {
            throw new Error(data.message || 'Không thể ẩn bình luận trên Facebook.');
        }

        // Chuyển sang khung kết quả thành công đẹp mắt
        const header = document.getElementById('fbHideModalHeader');
        const title = document.getElementById('fbHideModalTitle');
        if (header) header.style.background = 'linear-gradient(135deg,#059669 0%,#0f766e 100%)';
        if (title) title.innerHTML = '<i class="fas fa-shield-check" style="color:#a7f3d0;"></i> Đã Kích Hoạt Lá Chắn Bảo Vệ Fanpage';

        document.getElementById('fbHideResultHeadline').textContent = 'Đã Ẩn Bình Luận Thành Công Trên Facebook!';
        document.getElementById('fbHideResultSubtitle').textContent = data.message || 'Bình luận độc hại đã được ẩn khỏi công chúng qua Meta Graph API v21.0 và ghi nhận vào AuditLogs.';
        document.getElementById('fbHideDoneAuthor').textContent = activeFbHideContext.author;
        document.getElementById('fbHideDoneId').textContent = externalCommentId;
        const stBadge = document.getElementById('fbHideDoneStateBadge');
        if (stBadge) {
            stBadge.textContent = 'Đã ẩn công khai (is_hidden = true)';
            stBadge.style.background = '#fee2e2';
            stBadge.style.color = '#991b1b';
        }
        document.getElementById('fbHideDoneReason').textContent = reason;
        document.getElementById('fbHideDoneTime').textContent = new Date().toLocaleString('vi-VN');

        const unhideBtn = document.getElementById('btnUnhideFbComment');
        if (unhideBtn) unhideBtn.style.display = 'inline-flex';

        document.getElementById('fbHideConfirmView').style.display = 'none';
        document.getElementById('fbHideConfirmFooter').style.display = 'none';
        document.getElementById('fbHideSuccessView').style.display = 'block';
        document.getElementById('fbHideSuccessFooter').style.display = 'flex';

        if (activeFbHideContext.triggerBtn) {
            activeFbHideContext.triggerBtn.innerHTML = '<i class="fas fa-check-shield"></i> Đã ẩn trên FB';
            activeFbHideContext.triggerBtn.style.background = '#475569';
            activeFbHideContext.triggerBtn.style.borderColor = '#475569';
            activeFbHideContext.triggerBtn.disabled = true;
        }
        showToast(data.message || 'Đã ẩn bình luận trên Facebook Fanpage!', 'success');
        if (typeof loadAuditLogs === 'function') loadAuditLogs(1);
    } catch (err) {
        showToast(err.message || 'Lỗi kết nối khi ẩn bình luận Facebook.', 'error');
    } finally {
        if (confirmBtn) {
            confirmBtn.disabled = false;
            confirmBtn.innerHTML = origConfirmHtml;
        }
    }
}

async function unhideFacebookCommentFromModal() {
    const externalCommentId = document.getElementById('fbHideTargetCommentId')?.value?.trim();
    const unhideBtn = document.getElementById('btnUnhideFbComment');
    if (!externalCommentId) return;

    const orig = unhideBtn ? unhideBtn.innerHTML : '';
    if (unhideBtn) {
        unhideBtn.disabled = true;
        unhideBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang hiện lại...';
    }
    try {
        const res = await fetch(`/api/v1/social/facebook/comments/${encodeURIComponent(externalCommentId)}/hide`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ is_hidden: false, reason: 'Hoàn tác hiện lại bình luận từ Dashboard' })
        });
        const data = await res.json();
        if (data.status !== 'success') {
            throw new Error(data.message || 'Không thể hiện lại bình luận.');
        }

        document.getElementById('fbHideResultHeadline').textContent = 'Đã Hiện Lại Bình Luận Trên Facebook!';
        document.getElementById('fbHideResultSubtitle').textContent = data.message || 'Bình luận đã được khôi phục hiển thị công khai trên Fanpage.';
        const stBadge = document.getElementById('fbHideDoneStateBadge');
        if (stBadge) {
            stBadge.textContent = 'Đang hiển thị công khai (is_hidden = false)';
            stBadge.style.background = '#dcfce7';
            stBadge.style.color = '#166534';
        }
        if (unhideBtn) unhideBtn.style.display = 'none';
        if (activeFbHideContext.triggerBtn) {
            activeFbHideContext.triggerBtn.innerHTML = '<i class="fas fa-eye-slash"></i> Ẩn bình luận FB';
            activeFbHideContext.triggerBtn.style.background = '';
            activeFbHideContext.triggerBtn.style.borderColor = '';
            activeFbHideContext.triggerBtn.disabled = false;
        }
        showToast(data.message || 'Đã hiện lại bình luận trên Facebook!', 'success');
        if (typeof loadAuditLogs === 'function') loadAuditLogs(1);
    } catch (err) {
        showToast(err.message || 'Lỗi khi hiện lại bình luận.', 'error');
    } finally {
        if (unhideBtn) {
            unhideBtn.disabled = false;
            unhideBtn.innerHTML = orig;
        }
    }
}

window.loadFacebookPageCommandCenter = loadFacebookPageCommandCenter;
window.toggleFbAdminConfigPanel = toggleFbAdminConfigPanel;
window.saveFacebookCenterConfig = saveFacebookCenterConfig;
window.testFacebookCenterConnection = testFacebookCenterConnection;
window.exchangeFacebookLongLivedToken = exchangeFacebookLongLivedToken;
window.toggleFbAutoReplyLevel1 = toggleFbAutoReplyLevel1;
window.runFacebookDirectSync = runFacebookDirectSync;
window.openHideFacebookCommentModal = openHideFacebookCommentModal;
window.confirmHideFacebookComment = confirmHideFacebookComment;
window.unhideFacebookCommentFromModal = unhideFacebookCommentFromModal;

function autoDetectLivePlatformFromInput() {
    const val = (document.getElementById('liveSourceTarget')?.value || '').trim();
    const sel = document.getElementById('livePlatformSelect');
    if (!sel || !val) return;

    let detected = null;
    if (/(?:https?:\/\/)?(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)\//i.test(val)) {
        detected = 'YouTube';
    } else if (/(?:https?:\/\/)?(?:[^/]+\.)?tiktok\.com\//i.test(val)) {
        detected = 'TikTok';
    } else if (/(?:https?:\/\/)?(?:[^/]+\.)?(?:facebook\.com|fb\.watch|fb\.com)\//i.test(val)) {
        detected = 'Facebook';
    }

    if (detected && sel.value !== detected) {
        sel.value = detected;
        onLivePlatformChanged();
        showToast(`Đã tự động chuyển Nền tảng nguồn sang ${detected} theo đường dẫn vừa nhập.`, 'info');
    }
}

function onLivePlatformChanged() {
    const platform = (document.getElementById('livePlatformSelect')?.value || 'GoogleNewsRSS');
    const targetLabel = document.getElementById('liveSourceTargetLabel');
    const targetInput = document.getElementById('liveSourceTarget');
    const credRow = document.getElementById('liveCredentialRow');
    const secretLabel = document.getElementById('liveSecretLabel');
    const secretInput = document.getElementById('liveSecretInput');
    const secretHint = document.getElementById('liveSecretHint');
    if (!targetInput) return;

    if (platform === 'YouTube') {
        if (targetLabel) targetLabel.innerText = 'Đường dẫn Video / Shorts YouTube công khai';
        targetInput.placeholder = 'VD: https://www.youtube.com/watch?v=... hoặc https://youtu.be/...';
        if (credRow) credRow.style.display = 'flex';
        if (secretLabel) secretLabel.innerText = 'YouTube Data API v3 Key (Tùy chọn nếu đã cấu hình YOUTUBE_API_KEY)';
        if (secretInput) secretInput.placeholder = 'AIzaSy... (Để trống nếu đã cấu hình trong .env)';
        if (secretHint) secretHint.innerText = 'Miễn phí 10.000 lượt đọc/ngày từ Google Cloud Console.';
    } else if (platform === 'TikTok') {
        if (targetLabel) targetLabel.innerText = 'Đường dẫn Video TikTok công khai';
        targetInput.placeholder = 'VD: https://www.tiktok.com/@user/video/7123456789...';
        if (credRow) credRow.style.display = 'flex';
        if (secretLabel) secretLabel.innerText = 'Apify Free Token ($5 miễn phí/tháng - Khuyên dùng cho TikTok)';
        if (secretInput) secretInput.placeholder = 'apify_api_... (Để trống sẽ thử đọc qua TikTok oEmbed)';
        if (secretHint) secretHint.innerText = 'Hệ thống thử đọc qua TikTok oEmbed miễn phí; nếu TikTok chỉ trả về iframe nhúng hoặc bạn muốn kéo bình luận, hãy dùng Apify Free Token ($5/tháng).';
    } else if (platform === 'Facebook') {
        if (targetLabel) targetLabel.innerText = 'Đường dẫn Bài viết / Fanpage Facebook công khai';
        targetInput.placeholder = 'VD: https://www.facebook.com/tenfanpage/posts/...';
        if (credRow) credRow.style.display = 'flex';
        if (secretLabel) secretLabel.innerText = 'Apify Free Token (Bắt buộc với Facebook hoặc để trống nếu đã cấu hình .env)';
        if (secretInput) secretInput.placeholder = 'apify_api_... ($5/tháng miễn phí từ Apify)';
        if (secretHint) secretHint.innerText = 'Meta không mở API đọc công khai miễn phí trực tiếp; hoặc bạn có thể tải file JSON/CSV ở tab Tải lên File.';
    } else {
        if (targetLabel) targetLabel.innerText = 'Từ khóa tìm tin hoặc URL RSS Feed (0 VNĐ, không cần Key)';
        targetInput.placeholder = 'VD: tuyển sinh đại học hoặc https://vnexpress.net/rss/giao-duc.rss';
        if (credRow) credRow.style.display = 'none';
        if (secretInput) secretInput.value = '';
        if (secretHint) secretHint.innerText = '';
    }
}

/* --------------------------------------------------------------------------
   LIVE AI ACTION INSPECTOR & STREAMING CONTROLLER (MISSION CONTROL)
   -------------------------------------------------------------------------- */
let liveInspectorEventSource = null;
let liveInspectorTimerInterval = null;
let liveInspectorStartTime = 0;
let liveInspectorLatestDatasetId = null;

function clearLiveInspectorConsole() {
    const c = document.getElementById('liveInspectorConsole');
    if (c) c.innerHTML = '<div style="color:#64748b;">[SYSTEM] Log console đã được làm sạch.</div>';
}

function openLiveInspectorModal(targetUrl, platform) {
    const modal = document.getElementById('liveInspectorModal');
    if (!modal) return;

    if (liveInspectorEventSource) {
        try { liveInspectorEventSource.close(); } catch (e) {}
        liveInspectorEventSource = null;
    }
    if (liveInspectorTimerInterval) {
        clearInterval(liveInspectorTimerInterval);
        liveInspectorTimerInterval = null;
    }

    liveInspectorLatestDatasetId = null;
    liveInspectorStartTime = Date.now();

    const urlEl = document.getElementById('liveInspectorTargetUrl');
    if (urlEl) urlEl.innerText = targetUrl || '--';

    const pBadge = document.getElementById('liveInspectorPlatformBadge');
    if (pBadge) pBadge.innerText = platform || 'Live Source';

    const stageLabel = document.getElementById('liveInspectorStageLabel');
    if (stageLabel) {
        stageLabel.innerText = 'Đang khởi động kết nối...';
        stageLabel.style.color = '#38bdf8';
    }

    const beacon = document.getElementById('liveInspectorBeacon');
    if (beacon) {
        beacon.style.background = '#38bdf8';
        beacon.style.boxShadow = '0 0 10px #38bdf8';
    }

    const pBar = document.getElementById('liveInspectorProgressBar');
    if (pBar) pBar.style.width = '6%';

    for (let i = 1; i <= 4; i++) {
        const stepEl = document.getElementById(`inspectorStep${i}`);
        if (stepEl) {
            stepEl.style.borderColor = '#334155';
            stepEl.style.background = '#1e293b';
            const statusDiv = stepEl.querySelector('.step-status');
            if (statusDiv) {
                statusDiv.innerText = (i === 1) ? '⚡ Đang chạy...' : '⏳ Chờ';
                statusDiv.style.color = (i === 1) ? '#38bdf8' : '#94a3b8';
            }
        }
    }

    const consoleEl = document.getElementById('liveInspectorConsole');
    if (consoleEl) {
        const now = new Date().toLocaleTimeString('vi-VN');
        consoleEl.innerHTML = `<div style="color:#64748b;">[${now}] [MISSION_CONTROL] Khởi động AI Agent Live Action Inspector...</div>`;
    }

    const tickerCard = document.getElementById('liveInspectorItemsCard');
    const tickerList = document.getElementById('liveInspectorItemsList');
    if (tickerCard) tickerCard.style.display = 'none';
    if (tickerList) tickerList.innerHTML = '';

    const footerStatus = document.getElementById('liveInspectorStatusFooter');
    if (footerStatus) {
        footerStatus.innerHTML = '<i class="fas fa-spinner fa-spin" style="color:#38bdf8;"></i> AI Agent đang thực thi theo thời gian thực...';
    }
    const btnGo = document.getElementById('btnLiveInspectorOpenDecision');
    if (btnGo) btnGo.style.display = 'none';

    const timerEl = document.getElementById('liveInspectorTimer');
    if (timerEl) timerEl.innerText = '00:00.0';
    liveInspectorTimerInterval = setInterval(() => {
        const elapsed = Date.now() - liveInspectorStartTime;
        const totalSec = Math.floor(elapsed / 1000);
        const mins = String(Math.floor(totalSec / 60)).padStart(2, '0');
        const secs = String(totalSec % 60).padStart(2, '0');
        const tenths = Math.floor((elapsed % 1000) / 100);
        if (timerEl) timerEl.innerText = `${mins}:${secs}.${tenths}`;
    }, 100);

    modal.classList.add('open');
}

function closeLiveInspectorModal() {
    if (liveInspectorEventSource) {
        try { liveInspectorEventSource.close(); } catch (e) {}
        liveInspectorEventSource = null;
    }
    if (liveInspectorTimerInterval) {
        clearInterval(liveInspectorTimerInterval);
        liveInspectorTimerInterval = null;
    }
    const modal = document.getElementById('liveInspectorModal');
    if (modal) modal.classList.remove('open');
}

function onLiveInspectorGoDecision() {
    const dsId = liveInspectorLatestDatasetId;
    closeLiveInspectorModal();
    if (dsId) {
        openDecisionSupportForDataset(dsId);
    } else {
        switchTab('decision-support');
    }
}

function appendLiveInspectorLog(tag, message, timestamp) {
    const consoleEl = document.getElementById('liveInspectorConsole');
    if (!consoleEl) return;

    const timeStr = timestamp || new Date().toLocaleTimeString('vi-VN');
    const tagColors = {
        'AGENT': '#818cf8',
        'NET': '#38bdf8',
        'CONNECT': '#38bdf8',
        'SSRF': '#34d399',
        'EXTRACT': '#38bdf8',
        'ITEM': '#fbbf24',
        'STORAGE': '#a78bfa',
        'NLP': '#c084fc',
        'TREND': '#f472b6',
        'DECISION': '#60a5fa',
        'CONNECTOR': '#2dd4bf',
        'EVAL': '#a3e635',
        'WARN': '#f59e0b',
        'DONE': '#22c55e',
        'ERROR': '#ef4444'
    };
    const color = tagColors[tag] || '#94a3b8';

    const row = document.createElement('div');
    row.style.marginBottom = '2px';
    row.style.animation = 'fadeIn 0.2s ease';
    row.innerHTML = `<span style="color:#64748b;">[${escapeHtml(timeStr)}]</span> <strong style="color:${color};">[${escapeHtml(tag)}]</strong> <span style="color:#f1f5f9;">${escapeHtml(message)}</span>`;

    consoleEl.appendChild(row);
    consoleEl.scrollTop = consoleEl.scrollHeight;
}

function updateLiveInspectorStage(stage, stageName, percent) {
    const pBar = document.getElementById('liveInspectorProgressBar');
    if (pBar && typeof percent === 'number') {
        pBar.style.width = `${Math.min(100, Math.max(5, percent))}%`;
    }

    const stageLabel = document.getElementById('liveInspectorStageLabel');
    if (stageLabel && stageName) {
        stageLabel.innerText = stageName;
    }

    const activeStage = Number(stage || 1);
    for (let i = 1; i <= 4; i++) {
        const stepEl = document.getElementById(`inspectorStep${i}`);
        if (!stepEl) continue;
        const statusDiv = stepEl.querySelector('.step-status');

        if (i < activeStage) {
            stepEl.style.borderColor = '#059669';
            stepEl.style.background = '#064e3b22';
            if (statusDiv) {
                statusDiv.innerHTML = '<span style="color:#34d399;"><i class="fas fa-check"></i> Xong</span>';
            }
        } else if (i === activeStage) {
            stepEl.style.borderColor = '#0284c7';
            stepEl.style.background = '#0369a133';
            if (statusDiv) {
                statusDiv.innerHTML = '<span style="color:#38bdf8;"><i class="fas fa-circle-notch fa-spin"></i> Đang chạy</span>';
            }
        } else {
            stepEl.style.borderColor = '#334155';
            stepEl.style.background = '#1e293b';
            if (statusDiv) {
                statusDiv.innerText = '⏳ Chờ';
                statusDiv.style.color = '#94a3b8';
            }
        }
    }
}

function addLiveInspectorItemPreview(itemData) {
    const tickerCard = document.getElementById('liveInspectorItemsCard');
    const tickerList = document.getElementById('liveInspectorItemsList');
    if (!tickerCard || !tickerList) return;

    tickerCard.style.display = 'block';
    const itemEl = document.createElement('div');
    itemEl.style.cssText = 'background:#1e293b;padding:6px 10px;border-radius:4px;border-left:3px solid #38bdf8;margin-bottom:3px;animation:fadeIn 0.3s ease;';
    itemEl.innerHTML = `<strong>${escapeHtml(itemData.author || 'Tác giả')}:</strong> ${escapeHtml(itemData.snippet || '')}`;
    tickerList.appendChild(itemEl);
}

function streamLiveSource(streamUrl, targetName, platform) {
    openLiveInspectorModal(targetName, platform);

    liveInspectorEventSource = new EventSource(streamUrl);

    liveInspectorEventSource.onmessage = function (e) {
        if (!e.data) return;
        try {
            const evt = JSON.parse(e.data);
            handleLiveInspectorMessage(evt);
        } catch (err) {
            console.error('SSE parse error:', err, e.data);
        }
    };

    liveInspectorEventSource.onerror = function (err) {
        console.warn('SSE stream closed or error:', err);
        if (liveInspectorEventSource) {
            liveInspectorEventSource.close();
            liveInspectorEventSource = null;
        }
    };
}

function handleLiveInspectorMessage(evt) {
    if (!evt) return;

    if (evt.type === 'log' || evt.type === 'step') {
        appendLiveInspectorLog(evt.tag, evt.message, evt.timestamp);
        updateLiveInspectorStage(evt.stage, evt.stage_name, evt.progress);
    } else if (evt.type === 'item') {
        appendLiveInspectorLog(evt.tag, evt.message, evt.timestamp);
        if (evt.data) addLiveInspectorItemPreview(evt.data);
    } else if (evt.type === 'complete') {
        if (liveInspectorTimerInterval) {
            clearInterval(liveInspectorTimerInterval);
            liveInspectorTimerInterval = null;
        }
        updateLiveInspectorStage(4, 'Đã hoàn tất!', 100);
        appendLiveInspectorLog('DONE', evt.message || 'Toàn bộ quy trình AI Agent hoàn tất!', evt.timestamp);

        const beacon = document.getElementById('liveInspectorBeacon');
        if (beacon) {
            beacon.style.background = '#22c55e';
            beacon.style.boxShadow = '0 0 12px #22c55e';
        }

        const data = evt.data || {};
        liveInspectorLatestDatasetId = data.dataset_id;

        const step4 = document.getElementById('inspectorStep4');
        if (step4) {
            step4.style.borderColor = '#059669';
            step4.style.background = '#064e3b22';
            const sDiv = step4.querySelector('.step-status');
            if (sDiv) sDiv.innerHTML = '<span style="color:#34d399;"><i class="fas fa-check"></i> Xong</span>';
        }

        const statusFooter = document.getElementById('liveInspectorStatusFooter');
        if (statusFooter) {
            statusFooter.innerHTML = `<span style="color:#22c55e;font-weight:700;"><i class="fas fa-circle-check"></i> Hoàn tất! Dataset #${escapeHtml(String(data.dataset_id || '--'))} sẵn sàng.</span>`;
        }

        const btnGo = document.getElementById('btnLiveInspectorOpenDecision');
        if (btnGo) btnGo.style.display = 'inline-flex';

        invalidateSocialDatasetsCache();
        showToast(evt.message || 'AI Agent đã hoàn tất thu thập & phân tích!', 'success');
        loadLiveSources();

        if (liveInspectorEventSource) {
            liveInspectorEventSource.close();
            liveInspectorEventSource = null;
        }
    } else if (evt.type === 'error') {
        if (liveInspectorTimerInterval) {
            clearInterval(liveInspectorTimerInterval);
            liveInspectorTimerInterval = null;
        }
        appendLiveInspectorLog('ERROR', evt.message, evt.timestamp);

        const beacon = document.getElementById('liveInspectorBeacon');
        if (beacon) {
            beacon.style.background = '#ef4444';
            beacon.style.boxShadow = '0 0 10px #ef4444';
        }

        const stageLabel = document.getElementById('liveInspectorStageLabel');
        if (stageLabel) {
            stageLabel.innerText = 'Lỗi thực thi';
            stageLabel.style.color = '#ef4444';
        }

        const statusFooter = document.getElementById('liveInspectorStatusFooter');
        if (statusFooter) {
            statusFooter.innerHTML = `<span style="color:#ef4444;font-weight:600;"><i class="fas fa-circle-exclamation"></i> Lỗi: ${escapeHtml(evt.message || '')}</span>`;
        }

        showToast(evt.message || 'Lỗi trong quá trình quét dữ liệu.', 'danger');
        loadLiveSources();

        if (liveInspectorEventSource) {
            liveInspectorEventSource.close();
            liveInspectorEventSource = null;
        }
    }
}

/* ==========================================================================
   AI AGENT VISUAL FILE RPA INSPECTOR (SPREADSHEET LIVE SCANNER)
   ========================================================================== */
let fileRpaTimerInterval = null;
let fileRpaStartTime = 0;
let fileRpaLatestResultData = null;
let fileRpaLatestJobStatus = null;

function clearFileRpaConsole() {
    const c = document.getElementById('fileRpaConsole');
    if (c) c.innerHTML = '<div style="color:#64748b;">[SYSTEM] Log console đã được làm sạch.</div>';
}

function openFileRpaModal(file) {
    const modal = document.getElementById('fileRpaModal');
    if (!modal) return;

    if (fileRpaTimerInterval) {
        clearInterval(fileRpaTimerInterval);
        fileRpaTimerInterval = null;
    }

    fileRpaLatestResultData = null;
    fileRpaLatestJobStatus = null;
    fileRpaStartTime = Date.now();

    const fileNameEl = document.getElementById('fileRpaFileName');
    if (fileNameEl) fileNameEl.innerText = file.name || 'filename';

    const fileSizeEl = document.getElementById('fileRpaFileSize');
    if (fileSizeEl) fileSizeEl.innerText = formatBytes(file.size);

    const ext = file.name.substring(file.name.lastIndexOf('.')).toUpperCase();
    const formatBadge = document.getElementById('fileRpaFormatBadge');
    if (formatBadge) formatBadge.innerText = ext || 'FILE';

    const dimsEl = document.getElementById('fileRpaGridDimensions');
    if (dimsEl) dimsEl.innerText = 'Đang phân tích...';

    const hashEl = document.getElementById('fileRpaHash');
    if (hashEl) hashEl.innerText = 'Đang tính toán...';

    const beacon = document.getElementById('fileRpaBeacon');
    if (beacon) {
        beacon.style.background = '#38bdf8';
        beacon.style.boxShadow = '0 0 10px #38bdf8';
    }

    const pBar = document.getElementById('fileRpaProgressBar');
    if (pBar) pBar.style.width = '10%';

    for (let i = 1; i <= 4; i++) {
        const stepEl = document.getElementById(`fileRpaStep${i}`);
        if (stepEl) {
            stepEl.style.borderColor = '#334155';
            stepEl.style.background = '#1e293b';
            const sDiv = stepEl.querySelector('.step-status');
            if (sDiv) {
                sDiv.innerText = (i === 1) ? '⚡ Đang nạp...' : '⏳ Chờ';
                sDiv.style.color = (i === 1) ? '#38bdf8' : '#94a3b8';
            }
        }
    }

    const thead = document.getElementById('fileRpaTableHead');
    const tbody = document.getElementById('fileRpaTableBody');
    if (thead) thead.innerHTML = '<tr><th>Đang tải cấu trúc bảng...</th></tr>';
    if (tbody) tbody.innerHTML = '<tr><td style="color:#64748b;text-align:center;padding:24px;"><i class="fas fa-spinner fa-spin" style="margin-right:8px;color:#38bdf8;"></i>AI Agent đang nạp dữ liệu từ tệp...</td></tr>';

    const laser = document.getElementById('fileRpaLaserLine');
    if (laser) laser.classList.remove('active');

    const laserBadge = document.getElementById('fileRpaLaserBadge');
    if (laserBadge) {
        laserBadge.innerHTML = '<i class="fas fa-bolt"></i> Laser Scanner: Chờ nạp lưới...';
        laserBadge.style.color = '#94a3b8';
        laserBadge.style.borderColor = '#334155';
    }

    const consoleEl = document.getElementById('fileRpaConsole');
    if (consoleEl) {
        const now = new Date().toLocaleTimeString('vi-VN');
        consoleEl.innerHTML = `<div style="color:#64748b;">[${now}] [MISSION_CONTROL] Khởi động AI Agent Visual File RPA Inspector...</div>`;
    }

    const resBanner = document.getElementById('fileRpaResultBanner');
    if (resBanner) resBanner.style.display = 'none';

    const btnFinish = document.getElementById('btnFileRpaFinish');
    if (btnFinish) btnFinish.style.display = 'none';

    const statusFooter = document.getElementById('fileRpaStatusFooter');
    if (statusFooter) {
        statusFooter.innerHTML = '<i class="fas fa-spinner fa-spin" style="color:#38bdf8;"></i> AI Agent đang đọc và phân tích cấu trúc tệp...';
    }

    const timerEl = document.getElementById('fileRpaTimer');
    if (timerEl) timerEl.innerText = '00:00.0';
    fileRpaTimerInterval = setInterval(() => {
        const elapsed = Date.now() - fileRpaStartTime;
        const totalSec = Math.floor(elapsed / 1000);
        const mins = String(Math.floor(totalSec / 60)).padStart(2, '0');
        const secs = String(totalSec % 60).padStart(2, '0');
        const tenths = Math.floor((elapsed % 1000) / 100);
        if (timerEl) timerEl.innerText = `${mins}:${secs}.${tenths}`;
    }, 100);

    modal.classList.add('open');
}

function closeFileRpaModal() {
    const modal = document.getElementById('fileRpaModal');
    if (modal) modal.classList.remove('open');
    if (fileRpaTimerInterval) {
        clearInterval(fileRpaTimerInterval);
        fileRpaTimerInterval = null;
    }
    const laser = document.getElementById('fileRpaLaserLine');
    if (laser) laser.classList.remove('active');
}

function appendFileRpaLog(tag, message, timestamp) {
    const c = document.getElementById('fileRpaConsole');
    if (!c) return;
    const time = timestamp || new Date().toLocaleTimeString('vi-VN');
    let tagColor = '#38bdf8';
    if (tag === 'SANDBOX') tagColor = '#c084fc';
    else if (tag === 'SHA-256') tagColor = '#f59e0b';
    else if (tag === 'GRID') tagColor = '#06b6d4';
    else if (tag === 'LASER_SCAN') tagColor = '#10b981';
    else if (tag === 'ROUTING') tagColor = '#f472b6';
    else if (tag === 'COMPLETE') tagColor = '#22c55e';
    else if (tag === 'ERROR') tagColor = '#ef4444';

    const row = document.createElement('div');
    row.style.marginBottom = '4px';
    row.innerHTML = `<span style="color:#64748b;">[${time}]</span> <span style="color:${tagColor};font-weight:700;">[${escapeHtml(tag)}]</span> ${escapeHtml(message)}`;
    c.appendChild(row);
    c.scrollTop = c.scrollHeight;
}

function updateFileRpaStage(stageNum, stageName, progress) {
    const pBar = document.getElementById('fileRpaProgressBar');
    if (pBar && typeof progress === 'number') {
        pBar.style.width = `${Math.min(Math.max(progress, 5), 100)}%`;
    }

    for (let i = 1; i <= 4; i++) {
        const stepEl = document.getElementById(`fileRpaStep${i}`);
        if (!stepEl) continue;
        const sDiv = stepEl.querySelector('.step-status');

        if (i < stageNum) {
            stepEl.style.borderColor = '#059669';
            stepEl.style.background = '#064e3b22';
            if (sDiv) {
                sDiv.innerHTML = '<span style="color:#34d399;"><i class="fas fa-check"></i> Xong</span>';
            }
        } else if (i === stageNum) {
            stepEl.style.borderColor = '#0284c7';
            stepEl.style.background = '#0c4a6e33';
            if (sDiv) {
                sDiv.innerHTML = '<span style="color:#38bdf8;"><i class="fas fa-spinner fa-spin"></i> Đang chạy...</span>';
            }
        } else {
            stepEl.style.borderColor = '#334155';
            stepEl.style.background = '#1e293b';
            if (sDiv) {
                sDiv.innerHTML = '<span style="color:#94a3b8;">⏳ Chờ</span>';
            }
        }
    }
}

function renderFileRpaGrid(previewData) {
    const dimsEl = document.getElementById('fileRpaGridDimensions');
    if (dimsEl) {
        dimsEl.innerText = `${previewData.sheets?.length || 1} Sheet • ${previewData.total_cols || 0} Cột • ${previewData.total_rows || 0} Dòng`;
    }
    const hashEl = document.getElementById('fileRpaHash');
    if (hashEl && previewData.file_hash) {
        hashEl.innerText = previewData.file_hash.substring(0, 16) + '...';
    }

    const thead = document.getElementById('fileRpaTableHead');
    const tbody = document.getElementById('fileRpaTableBody');
    if (!thead || !tbody) return;

    const cols = previewData.columns || [];
    const rows = previewData.rows || [];

    if (cols.length === 0) {
        thead.innerHTML = '<tr><th>Không tìm thấy cột</th></tr>';
        tbody.innerHTML = '<tr><td style="color:#64748b;text-align:center;">Dữ liệu bảng trống</td></tr>';
        return;
    }

    let headHtml = '<tr><th style="width:40px;text-align:center;color:#64748b;">#</th>';
    cols.forEach((col, idx) => {
        headHtml += `<th id="rpaColTh_${idx}">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
                <span>${escapeHtml(col)}</span>
                <span style="font-size:0.65rem;color:#64748b;font-weight:normal;">[${String.fromCharCode(65 + (idx % 26))}]</span>
            </div>
            <div id="rpaColTag_${idx}"></div>
        </th>`;
    });
    headHtml += '</tr>';
    thead.innerHTML = headHtml;

    let bodyHtml = '';
    rows.forEach((row, rIdx) => {
        bodyHtml += `<tr><td style="text-align:center;color:#64748b;font-weight:600;background:#0f172a55;">${rIdx + 1}</td>`;
        cols.forEach((col, cIdx) => {
            const val = row[col] !== undefined ? String(row[col]) : '';
            bodyHtml += `<td id="rpaCell_${rIdx}_${cIdx}">${escapeHtml(val)}</td>`;
        });
        bodyHtml += '</tr>';
    });
    tbody.innerHTML = bodyHtml;

    const laser = document.getElementById('fileRpaLaserLine');
    if (laser) laser.classList.add('active');

    const laserBadge = document.getElementById('fileRpaLaserBadge');
    if (laserBadge) {
        laserBadge.innerHTML = '<i class="fas fa-bolt"></i> Laser Scanner: Đang quét...';
        laserBadge.style.color = '#34d399';
        laserBadge.style.borderColor = '#059669';
    }
}

function highlightFileRpaColumn(scanData) {
    const colIdx = scanData.col_index;
    const th = document.getElementById(`rpaColTh_${colIdx}`);
    if (th) {
        th.classList.add('col-active');
        setTimeout(() => th.classList.remove('col-active'), 1200);
    }

    for (let r = 0; r < 12; r++) {
        const cell = document.getElementById(`rpaCell_${r}_${colIdx}`);
        if (cell) {
            cell.classList.add('cell-scanned');
        }
    }

    if (scanData.matched_tag && scanData.tag_label) {
        const tagContainer = document.getElementById(`rpaColTag_${colIdx}`);
        if (tagContainer) {
            let tagClass = 'col-tag-general';
            if (scanData.matched_tag === 'AdmissionsLead') tagClass = 'col-tag-admissions';
            else if (scanData.matched_tag === 'TuitionPayment') tagClass = 'col-tag-tuition';
            else if (scanData.matched_tag === 'SemesterGrade') tagClass = 'col-tag-grade';
            else if (scanData.matched_tag === 'SocialMediaDataset') tagClass = 'col-tag-social';
            else if (scanData.matched_tag === 'StudentAffairsRecord') tagClass = 'col-tag-student-affairs';

            tagContainer.innerHTML = `<span class="col-tag-badge ${tagClass}"><i class="fas fa-tag"></i> ${escapeHtml(scanData.tag_label)}</span>`;
        }
    }
}

function onFileRpaFinishAndSwitch() {
    closeFileRpaModal();
    invalidateSocialDatasetsCache();
    if (fileRpaLatestResultData) {
        currentPendingJobData = fileRpaLatestResultData;
        renderClassificationResult(fileRpaLatestResultData, fileRpaLatestJobStatus || 'Classified');
        if (typeof bindActiveFileToChat === 'function') {
            bindActiveFileToChat({
                jobId: fileRpaLatestResultData.job_id,
                fileName: fileRpaLatestResultData.file_name
            });
        }
        const card = document.getElementById('classificationResultCard');
        if (card) {
            card.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
    }
}

async function streamVisualFileRpa(file) {
    const btn = document.getElementById('btnStartClassify');
    if (btn) btn.disabled = true;

    openFileRpaModal(file);

    const formData = new FormData();
    formData.append('file', file);

    const streamUrl = (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.classifyStream)
        ? window.AGENT_CONFIG.endpoints.classifyStream
        : '/api/v1/agent/ingestion/classify-stream';

    try {
        const res = await fetch(streamUrl, {
            method: 'POST',
            body: formData
        });

        if (!res.ok) {
            let errMsg = 'Lỗi kết nối máy chủ.';
            try {
                const errData = await res.json();
                errMsg = errData.message || errMsg;
            } catch (e) {}
            appendFileRpaLog('ERROR', errMsg);
            const statusFooter = document.getElementById('fileRpaStatusFooter');
            if (statusFooter) {
                statusFooter.innerHTML = `<span style="color:#ef4444;"><i class="fas fa-triangle-exclamation"></i> ${escapeHtml(errMsg)}</span>`;
            }
            if (btn) btn.disabled = false;
            return;
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder('utf-8');
        let buffer = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n\n');
            buffer = lines.pop();

            for (const chunk of lines) {
                if (!chunk.trim()) continue;
                const chunkLines = chunk.split('\n');
                for (const line of chunkLines) {
                    if (line.startsWith('data: ')) {
                        const jsonStr = line.slice(6).trim();
                        if (!jsonStr) continue;
                        try {
                            const evt = JSON.parse(jsonStr);
                            handleFileRpaEvent(evt);
                        } catch (err) {
                            console.warn('File RPA parse chunk error:', err, jsonStr);
                        }
                    }
                }
            }
        }

        if (btn) btn.disabled = false;

    } catch (err) {
        console.error('Lỗi Visual File RPA:', err);
        appendFileRpaLog('ERROR', `Lỗi mạng hoặc kết nối bị gián đoạn: ${err.message}`);
        if (btn) btn.disabled = false;
    }
}

function handleFileRpaEvent(evt) {
    if (!evt) return;

    if (evt.type === 'log') {
        appendFileRpaLog(evt.tag, evt.message, evt.timestamp);
        updateFileRpaStage(evt.stage, evt.stage_name, evt.progress);
    } else if (evt.type === 'preview') {
        renderFileRpaGrid(evt);
    } else if (evt.type === 'scan_column') {
        highlightFileRpaColumn(evt);
        if (typeof evt.progress === 'number') {
            const pBar = document.getElementById('fileRpaProgressBar');
            if (pBar) pBar.style.width = `${evt.progress}%`;
        }
    } else if (evt.type === 'complete') {
        if (fileRpaTimerInterval) {
            clearInterval(fileRpaTimerInterval);
            fileRpaTimerInterval = null;
        }

        updateFileRpaStage(4, 'Đã hoàn tất!', 100);
        appendFileRpaLog('COMPLETE', evt.message || 'Hoàn tất quy trình Visual File RPA!', new Date().toLocaleTimeString('vi-VN'));

        const beacon = document.getElementById('fileRpaBeacon');
        if (beacon) {
            beacon.style.background = '#22c55e';
            beacon.style.boxShadow = '0 0 12px #22c55e';
        }

        const laser = document.getElementById('fileRpaLaserLine');
        if (laser) laser.classList.remove('active');

        const laserBadge = document.getElementById('fileRpaLaserBadge');
        if (laserBadge) {
            laserBadge.innerHTML = '<i class="fas fa-check-circle"></i> Laser Scanner: Hoàn tất quét';
            laserBadge.style.color = '#34d399';
            laserBadge.style.borderColor = '#059669';
        }

        fileRpaLatestResultData = evt.data;
        fileRpaLatestJobStatus = evt.job_status;

        const resBanner = document.getElementById('fileRpaResultBanner');
        const resTitle = document.getElementById('fileRpaResultTitle');
        const resSub = document.getElementById('fileRpaResultSubtitle');
        if (resBanner && evt.data) {
            resBanner.style.display = 'block';
            const dept = evt.data.suggested_department || {};
            const conf = Math.round((evt.data.confidence_score || 0) * 100);
            if (resTitle) resTitle.innerText = `Phân loại thành công: ${evt.data.detected_data_type || 'Dữ liệu'}`;
            if (resSub) resSub.innerText = `Độ tin cậy: ${conf}% • Đề xuất: ${dept.department_name || dept.department_code || 'Chưa định tuyến'} • Số bản ghi: ${evt.data.total_records || '--'}`;
        }

        const statusFooter = document.getElementById('fileRpaStatusFooter');
        if (statusFooter) {
            statusFooter.innerHTML = `<span style="color:#22c55e;font-weight:700;"><i class="fas fa-circle-check"></i> Hoàn tất! Job #${evt.job_id} sẵn sàng.</span>`;
        }

        const btnFinish = document.getElementById('btnFileRpaFinish');
        if (btnFinish) btnFinish.style.display = 'inline-flex';

        showToast(`Tệp tin đã được phân loại thành công! (Mã Job #${evt.job_id})`, 'success');
        loadDashboardStats();
    } else if (evt.type === 'error') {
        appendFileRpaLog('ERROR', evt.message || 'Lỗi xảy ra trong quá trình quét.', new Date().toLocaleTimeString('vi-VN'));
        const statusFooter = document.getElementById('fileRpaStatusFooter');
        if (statusFooter) {
            statusFooter.innerHTML = `<span style="color:#ef4444;"><i class="fas fa-triangle-exclamation"></i> ${escapeHtml(evt.message || 'Lỗi xử lý')}</span>`;
        }
    }
}

async function startLiveSourceFetch() {
    const platform = document.getElementById('livePlatformSelect')?.value || 'GoogleNewsRSS';
    const connectorName = (document.getElementById('liveConnectorName')?.value || '').trim();
    const sourceTarget = (document.getElementById('liveSourceTarget')?.value || '').trim();
    const secretVal = (document.getElementById('liveSecretInput')?.value || '').trim();
    const scheduleVal = parseInt(document.getElementById('liveScheduleSelect')?.value || '0', 10) || 0;
    const maxItems = parseInt(document.getElementById('liveMaxItems')?.value || '20', 10) || 20;
    const saveConnector = Boolean(document.getElementById('liveSaveConnectorChk')?.checked);
    const visualBrowser = Boolean(document.getElementById('liveVisualBrowserChk')?.checked ?? true);
    const analysisMode = document.querySelector('input[name="liveAnalysisMode"]:checked')?.value || 'gemini';

    if (!sourceTarget) {
        showToast('Vui lòng nhập đường dẫn Link (URL) hoặc Từ khóa cần đọc.', 'warning');
        return;
    }

    const queryParams = new URLSearchParams({
        platform_type: platform,
        source_target: sourceTarget,
        connector_name: connectorName,
        schedule_interval_minutes: scheduleVal,
        max_items: maxItems,
        save_connector: saveConnector,
        visual_browser: visualBrowser ? 'true' : 'false',
        analysis_mode: analysisMode
    });
    if (secretVal) {
        if (platform === 'YouTube') {
            queryParams.append('api_key', secretVal);
        } else if (platform === 'TikTok' || platform === 'Facebook') {
            queryParams.append('apify_token', secretVal);
        }
    }

    const streamUrl = `/api/v1/social/live-sources/stream-fetch?${queryParams.toString()}`;
    streamLiveSource(streamUrl, sourceTarget, platform);
}

async function loadLiveSources() {
    const tbody = document.getElementById('liveSourcesTableBody');
    if (!tbody) return;

    try {
        const res = await fetch('/api/v1/social/live-sources');
        const payload = await res.json();
        const connectors = (payload.data && payload.data.connectors) ? payload.data.connectors : [];

        if (connectors.length === 0) {
            tbody.innerHTML = `
                <tr>
                    <td colspan="6" style="text-align:center;color:var(--agent-text-muted);padding:24px;">
                        Chưa có nguồn thu thập tự động nào. Hãy nhập link hoặc từ khóa ở phía trên để bắt đầu!
                    </td>
                </tr>
            `;
            return;
        }

        tbody.innerHTML = connectors.map(c => {
            const cid = Number(c.ConnectorID);
            const mins = Number(c.ScheduleIntervalMinutes || 0);
            const schedLabel = mins > 0 ? `Mỗi ${mins} phút` : 'Thủ công';
            const isActive = Boolean(c.IsActive);
            const statusBadge = c.LastStatus
                ? `<span class="status-badge ${c.LastStatus === 'Failed' ? 'badge-rejected' : 'badge-classified'}">${escapeHtml(c.LastStatus)}</span>`
                : '<span class="status-badge">Chưa chạy</span>';
            const lastErrHtml = c.LastError
                ? `<div style="font-size:0.72rem;color:#b91c1c;margin-top:3px;max-width:240px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${escapeHtml(c.LastError)}">${escapeHtml(c.LastError)}</div>`
                : '';

            return `
                <tr>
                    <td>
                        <div style="font-weight:700;color:var(--agent-text-main);">${escapeHtml(c.ConnectorName || 'Nguồn Live')}</div>
                        <div style="font-size:0.76rem;color:var(--agent-text-muted);max-width:280px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;" title="${escapeHtml(c.SourceTarget || '')}">
                            ${escapeHtml(c.SourceTarget || '')}
                        </div>
                    </td>
                    <td><span class="status-badge badge-classified">${escapeHtml(c.PlatformType || '--')}</span></td>
                    <td>
                        <div>${escapeHtml(schedLabel)}</div>
                        <div style="font-size:0.74rem;color:${isActive ? '#047857' : '#64748b'};">
                            ${isActive ? '● Đang bật' : '○ Đang tạm dừng'}
                        </div>
                    </td>
                    <td>
                        ${statusBadge}
                        <div style="font-size:0.74rem;color:var(--agent-text-muted);margin-top:2px;">${escapeHtml(c.LastRunAt || 'Chưa có')}</div>
                        ${lastErrHtml}
                    </td>
                    <td>
                        ${c.LastDatasetID ? `
                            <button type="button" class="btn-agent btn-agent-secondary btn-agent-sm" onclick="openDecisionSupportForDataset(${Number(c.LastDatasetID)})">
                                <i class="fas fa-chart-pie"></i> Dataset #${Number(c.LastDatasetID)}
                            </button>
                        ` : '<span style="color:var(--agent-text-muted);font-size:0.8rem;">--</span>'}
                    </td>
                    <td style="text-align:right;white-space:nowrap;">
                        <button type="button" class="btn-agent btn-agent-primary btn-agent-sm" onclick="runSavedLiveSource(${cid})" title="Quét lại ngay">
                            <i class="fas fa-play"></i>
                        </button>
                        <button type="button" class="btn-agent btn-agent-secondary btn-agent-sm" onclick="toggleSavedLiveSource(${cid}, ${!isActive})" title="${isActive ? 'Tạm dừng lịch' : 'Kích hoạt lịch'}">
                            <i class="fas ${isActive ? 'fa-pause' : 'fa-check'}"></i>
                        </button>
                        <button type="button" class="btn-agent btn-agent-secondary btn-agent-sm" onclick="deleteSavedLiveSource(${cid})" title="Xóa nguồn">
                            <i class="fas fa-trash" style="color:#b91c1c;"></i>
                        </button>
                    </td>
                </tr>
            `;
        }).join('');
    } catch (err) {
        console.error('Load live sources error:', err);
    }
}

function runSavedLiveSource(connectorId) {
    const visualBrowser = Boolean(document.getElementById('liveVisualBrowserChk')?.checked ?? true);
    const analysisMode = document.querySelector('input[name="liveAnalysisMode"]:checked')?.value || 'gemini';
    const streamUrl = `/api/v1/social/live-sources/${connectorId}/stream-run?visual_browser=${visualBrowser ? 'true' : 'false'}&analysis_mode=${analysisMode}`;
    streamLiveSource(streamUrl, `Nguồn Theo Dõi #${connectorId}`, 'Live Source');
}

async function toggleSavedLiveSource(connectorId, nextActive) {
    try {
        const res = await fetch(`/api/v1/social/live-sources/${connectorId}/toggle`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ is_active: nextActive })
        });
        const payload = await res.json();
        if (!res.ok || payload.status !== 'success') {
            showToast(payload.message || 'Không thể cập nhật trạng thái.', 'danger');
            return;
        }
        showToast(nextActive ? 'Đã kích hoạt nguồn theo dõi.' : 'Đã tạm dừng nguồn theo dõi.', 'success');
        loadLiveSources();
    } catch (err) {
        showToast('Lỗi kết nối khi thay đổi trạng thái.', 'danger');
    }
}

function deleteSavedLiveSource(connectorId) {
    openConfirmModal(
        'Xóa Nguồn Dữ Liệu Theo Dõi',
        `Bạn có chắc chắn muốn xóa cấu hình nguồn dữ liệu <strong>#${connectorId}</strong> khỏi danh sách theo dõi?<br><span style="display:block;margin-top:10px;font-size:0.83rem;color:#64748b;line-height:1.5;"><i class="fas fa-circle-info" style="color:var(--agent-teal);margin-right:5px;"></i>Lưu ý: Thao tác này sẽ hủy lịch quét của nguồn, nhưng các Dataset và kết quả phân tích AI đã thu thập trước đó vẫn được lưu trữ nguyên vẹn trong hệ thống.</span>`,
        async () => {
            try {
                const res = await fetch(`/api/v1/social/live-sources/${connectorId}`, { method: 'DELETE' });
                const payload = await res.json();
                if (!res.ok || payload.status !== 'success') {
                    showToast(payload.message || 'Không thể xóa nguồn dữ liệu.', 'danger');
                    return;
                }
                showToast(payload.message || 'Đã xóa nguồn dữ liệu thành công.', 'success');
                loadLiveSources();
            } catch (err) {
                showToast('Lỗi kết nối khi xóa nguồn dữ liệu.', 'danger');
            }
        },
        {
            danger: true,
            confirmText: 'Xóa Nguồn Ngay',
            confirmIcon: 'fas fa-trash-can'
        }
    );
}

function openDecisionSupportForDataset(datasetId) {
    if (!datasetId) return;
    currentDecisionDatasetId = Number(datasetId);
    if (typeof bindActiveFileToChat === 'function') {
        bindActiveFileToChat({ datasetId: Number(datasetId) });
    }
    invalidateSocialDatasetsCache();
    switchTab('decision-support');
    loadDecisionSupportTab(true);
}

/* ========================================================================== */
/* CHATBOT TƯ VẤN: FRONTEND ORCHESTRATION & FILE SELECTOR                    */
/* ========================================================================== */

let activeFileChatContext = {
    jobId: null,
    datasetId: null,
    filePath: null,
    fileName: null,
    rowCount: 0,
    domainType: null
};
let fileChatAvailableFiles = [];
let fileChatHistory = [];
let hasLoadedFileChatContext = false;
let isFileChatLoadingFiles = false;

function renderFileChatMarkdown(text) {
    if (!text) return '';
    let escaped = escapeHtml(text);

    // Markdown Headers
    escaped = escaped.replace(/^### (.*$)/gim, '<h4 style="font-size:0.86rem;font-weight:700;color:#38bdf8;margin:8px 0 4px 0;">$1</h4>');
    escaped = escaped.replace(/^## (.*$)/gim, '<h3 style="font-size:0.92rem;font-weight:700;color:#38bdf8;margin:10px 0 6px 0;">$1</h3>');
    escaped = escaped.replace(/^# (.*$)/gim, '<h2 style="font-size:0.98rem;font-weight:700;color:#38bdf8;margin:12px 0 8px 0;">$1</h2>');

    // Bold **text**
    escaped = escaped.replace(/\*\*(.*?)\*\*/g, '<strong style="color:#f8fafc;font-weight:700;">$1</strong>');

    // Inline code `code`
    escaped = escaped.replace(/`([^`]+)`/g, '<code style="background:rgba(255,255,255,0.12);padding:2px 6px;border-radius:4px;font-size:0.8rem;color:#38bdf8;font-family:monospace;">$1</code>');

    // Bullet points (- or *)
    const lines = escaped.split('\n');
    let inList = false;
    const formattedLines = [];

    for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        const trimmed = line.trim();
        if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
            if (!inList) {
                formattedLines.push('<ul style="margin:6px 0 6px 18px;padding:0;list-style-type:disc;">');
                inList = true;
            }
            formattedLines.push(`<li style="margin-bottom:4px;color:#e2e8f0;">${trimmed.substring(2)}</li>`);
        } else {
            if (inList) {
                formattedLines.push('</ul>');
                inList = false;
            }
            if (trimmed.length > 0) {
                formattedLines.push(`<p style="margin:4px 0;line-height:1.55;">${trimmed}</p>`);
            }
        }
    }
    if (inList) {
        formattedLines.push('</ul>');
    }

    return formattedLines.join('');
}

function appendFileChatSystemNote(htmlContent) {
    const container = document.getElementById('fileChatMessagesContainer');
    if (!container) return;
    const noteDiv = document.createElement('div');
    noteDiv.className = 'file-chat-sys-note';
    noteDiv.innerHTML = `<div style="text-align:center;font-size:0.75rem;color:#94a3b8;background:rgba(30,41,59,0.7);padding:6px 14px;border-radius:8px;border:1px dashed rgba(56,189,248,0.3);margin:6px auto;max-width:92%;line-height:1.45;">${htmlContent}</div>`;
    container.appendChild(noteDiv);
    container.scrollTop = container.scrollHeight;
}

async function loadFileChatAvailableFiles(preferredSelection = null) {
    if (isFileChatLoadingFiles) return;
    isFileChatLoadingFiles = true;

    const selectEl = document.getElementById('fileChatFileSelect');
    const badgeStats = document.getElementById('fileChatRowCount');

    try {
        const resp = await fetch('/api/v1/agent/ingestion/chat/files');
        const resJson = await resp.json();

        if (resJson.status === 'success' && resJson.data && Array.isArray(resJson.data.files)) {
            fileChatAvailableFiles = resJson.data.files;
        } else {
            fileChatAvailableFiles = [];
        }

        if (!selectEl) return;

        if (fileChatAvailableFiles.length === 0) {
            selectEl.innerHTML = '<option value="">-- Chưa có tệp dữ liệu nào --</option>';
            if (badgeStats) badgeStats.innerText = '0 dòng';
            activeFileChatContext = {
                jobId: null,
                datasetId: null,
                filePath: null,
                fileName: null,
                rowCount: 0,
                domainType: null
            };
            hasLoadedFileChatContext = false;
            return;
        }

        selectEl.innerHTML = '';
        fileChatAvailableFiles.forEach(f => {
            const opt = document.createElement('option');
            opt.value = f.id;
            opt.innerText = f.label || f.file_name;
            selectEl.appendChild(opt);
        });

        // Xác định tệp cần active
        let matchedFile = null;
        if (preferredSelection) {
            if (preferredSelection.id) {
                matchedFile = fileChatAvailableFiles.find(f => f.id === preferredSelection.id);
            }
            if (!matchedFile && preferredSelection.jobId) {
                matchedFile = fileChatAvailableFiles.find(f => f.job_id === Number(preferredSelection.jobId));
            }
            if (!matchedFile && preferredSelection.datasetId) {
                matchedFile = fileChatAvailableFiles.find(f => f.dataset_id === Number(preferredSelection.datasetId));
            }
            if (!matchedFile && preferredSelection.filePath) {
                matchedFile = fileChatAvailableFiles.find(f => f.file_path && f.file_path.toLowerCase() === preferredSelection.filePath.toLowerCase());
            }
            if (!matchedFile && preferredSelection.fileName) {
                matchedFile = fileChatAvailableFiles.find(f => f.file_name && f.file_name.toLowerCase() === preferredSelection.fileName.toLowerCase());
            }
        }

        if (!matchedFile && activeFileChatContext.jobId) {
            matchedFile = fileChatAvailableFiles.find(f => f.job_id === activeFileChatContext.jobId);
        }
        if (!matchedFile && activeFileChatContext.datasetId) {
            matchedFile = fileChatAvailableFiles.find(f => f.dataset_id === activeFileChatContext.datasetId);
        }
        if (!matchedFile && activeFileChatContext.filePath) {
            matchedFile = fileChatAvailableFiles.find(f => f.file_path && f.file_path.toLowerCase() === activeFileChatContext.filePath.toLowerCase());
        }
        if (!matchedFile && typeof currentDecisionDatasetId !== 'undefined' && currentDecisionDatasetId) {
            matchedFile = fileChatAvailableFiles.find(f => f.dataset_id === Number(currentDecisionDatasetId));
        }

        // Nếu không khớp, chọn tệp đầu tiên
        if (!matchedFile && fileChatAvailableFiles.length > 0) {
            matchedFile = fileChatAvailableFiles[0];
        }

        if (matchedFile) {
            selectEl.value = matchedFile.id;
            activeFileChatContext.jobId = matchedFile.job_id || null;
            activeFileChatContext.datasetId = matchedFile.dataset_id || null;
            activeFileChatContext.filePath = matchedFile.file_path || null;
            activeFileChatContext.fileName = matchedFile.file_name || 'Tệp dữ liệu';
            activeFileChatContext.rowCount = matchedFile.total_rows || 0;

            if (badgeStats) {
                badgeStats.innerText = `${(matchedFile.total_rows || 0).toLocaleString('vi-VN')} dòng`;
            }

            loadFileChatContext({ forceReload: false });
        }
    } catch (err) {
        console.error('Lỗi tải danh sách tệp chat:', err);
        if (selectEl) {
            selectEl.innerHTML = '<option value="">-- Lỗi tải danh sách tệp --</option>';
        }
    } finally {
        isFileChatLoadingFiles = false;
    }
}

function onFileChatFileSelected(selectedId) {
    if (!selectedId) return;
    const fileItem = fileChatAvailableFiles.find(f => f.id === selectedId);
    if (!fileItem) return;

    activeFileChatContext.jobId = fileItem.job_id || null;
    activeFileChatContext.datasetId = fileItem.dataset_id || null;
    activeFileChatContext.filePath = fileItem.file_path || null;
    activeFileChatContext.fileName = fileItem.file_name || 'Tệp dữ liệu';
    activeFileChatContext.rowCount = fileItem.total_rows || 0;

    const badgeStats = document.getElementById('fileChatRowCount');
    if (badgeStats) {
        badgeStats.innerText = `${(fileItem.total_rows || 0).toLocaleString('vi-VN')} dòng`;
    }

    loadFileChatContext({ forceReload: true, silent: true });

    appendFileChatSystemNote(`🔄 Đã chuyển sang hỏi đáp tệp tin: <strong>${escapeHtml(fileItem.file_name)}</strong> (${(fileItem.total_rows || 0).toLocaleString('vi-VN')} bản ghi/dòng). Bạn có thể đặt câu hỏi về dữ liệu của tệp này ngay!`);
}

function toggleFileChatDrawer() {
    const drawer = document.getElementById('fileChatDrawer');
    if (!drawer) return;
    const isOpen = drawer.classList.contains('open');
    if (isOpen) {
        drawer.classList.remove('open');
    } else {
        drawer.classList.add('open');
        if (fileChatAvailableFiles.length === 0) {
            loadFileChatAvailableFiles();
        } else if (!hasLoadedFileChatContext || !activeFileChatContext.fileName) {
            loadFileChatContext();
        }
        setTimeout(() => {
            const input = document.getElementById('fileChatInputText');
            if (input) input.focus();
        }, 150);
    }
}

function bindActiveFileToChat(opts = {}) {
    if (opts.jobId) activeFileChatContext.jobId = Number(opts.jobId);
    if (opts.datasetId) activeFileChatContext.datasetId = Number(opts.datasetId);
    if (opts.filePath) activeFileChatContext.filePath = opts.filePath;
    if (opts.fileName) activeFileChatContext.fileName = opts.fileName;
    if (opts.rowCount) activeFileChatContext.rowCount = Number(opts.rowCount);

    // Tự động làm mới danh sách tệp và chọn tệp vừa được bind
    loadFileChatAvailableFiles(opts);
}

async function loadFileChatContext(opts = {}) {
    const { forceReload = false, silent = false } = opts;
    const badgeStats = document.getElementById('fileChatRowCount');
    const chipsContainer = document.getElementById('fileChatQuickChips');

    // Xác định ID ngữ cảnh ưu tiên: từ active context hoặc từ tab hiện tại
    let targetJobId = activeFileChatContext.jobId || null;
    let targetDatasetId = activeFileChatContext.datasetId || null;
    let targetFilePath = activeFileChatContext.filePath || null;

    if (!targetDatasetId && typeof currentDecisionDatasetId !== 'undefined' && currentDecisionDatasetId) {
        targetDatasetId = currentDecisionDatasetId;
    }
    if (!targetJobId && typeof currentDetailJobId !== 'undefined' && currentDetailJobId) {
        targetJobId = currentDetailJobId;
    }

    if (!targetJobId && !targetDatasetId && !targetFilePath) {
        if (badgeStats) badgeStats.innerText = '0 dòng';
        if (chipsContainer) {
            chipsContainer.innerHTML = '<span style="font-size:0.74rem;color:#64748b;">Chọn một tệp từ danh sách bên trên hoặc tải tệp lên để Chatbot tư vấn giải đáp.</span>';
        }
        return;
    }

    try {
        const url = (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.fileChatContext)
            || '/api/v1/agent/ingestion/chat/context';

        const params = new URLSearchParams();
        if (targetJobId) params.append('job_id', targetJobId);
        if (targetDatasetId) params.append('dataset_id', targetDatasetId);
        if (targetFilePath) params.append('file_path', targetFilePath);

        const resp = await fetch(`${url}?${params.toString()}`);
        const resJson = await resp.json();

        if (resJson.status === 'success' && resJson.data) {
            const d = resJson.data;
            const ctx = d.file_info || d.context || {};
            activeFileChatContext.fileName = ctx.file_name || activeFileChatContext.fileName || 'Tệp dữ liệu';
            activeFileChatContext.rowCount = ctx.total_rows || activeFileChatContext.rowCount || 0;
            activeFileChatContext.domainType = ctx.domain_type || 'General';
            activeFileChatContext.jobId = ctx.job_id || targetJobId;
            activeFileChatContext.datasetId = ctx.dataset_id || targetDatasetId;
            hasLoadedFileChatContext = true;

            if (badgeStats) badgeStats.innerText = `${activeFileChatContext.rowCount.toLocaleString('vi-VN')} dòng`;

            renderFileChatSuggestions(d.suggested_questions || []);
            if (forceReload && !silent) {
                showToast(`Đã đồng bộ ngữ cảnh: ${activeFileChatContext.fileName}`, 'success');
            }
        } else {
            if (badgeStats) badgeStats.innerText = '--';
            if (chipsContainer) chipsContainer.innerHTML = '<span style="font-size:0.74rem;color:#ef4444;">Không tìm thấy tệp.</span>';
        }
    } catch (err) {
        console.error('Lỗi nạp ngữ cảnh tệp:', err);
    }
}

function renderFileChatSuggestions(suggestions) {
    const chipsContainer = document.getElementById('fileChatQuickChips');
    if (!chipsContainer) return;

    if (!suggestions || suggestions.length === 0) {
        chipsContainer.innerHTML = '<span style="font-size:0.74rem;color:#64748b;">(Chưa có gợi ý)</span>';
        return;
    }

    chipsContainer.innerHTML = '';
    suggestions.forEach(q => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'file-chat-chip';
        chip.innerText = q;
        chip.onclick = () => {
            sendFileChatMessage(q);
        };
        chipsContainer.appendChild(chip);
    });
}

function handleFileChatSubmit(event) {
    if (event) event.preventDefault();
    sendFileChatMessage();
}

async function sendFileChatMessage(customText) {
    const input = document.getElementById('fileChatInputText');
    const sendBtn = document.getElementById('btnSendFileChat');
    const typing = document.getElementById('fileChatTypingIndicator');
    const msgContainer = document.getElementById('fileChatMessagesContainer');

    const question = (customText || (input ? input.value : '')).trim();
    if (!question) return;

    if (input) input.value = '';
    if (sendBtn) sendBtn.disabled = true;

    // Hiển thị bong bóng câu hỏi người dùng
    appendFileChatMessage('user', question);
    fileChatHistory.push({ role: 'user', content: question });

    if (typing) typing.style.display = 'flex';
    if (msgContainer) msgContainer.scrollTop = msgContainer.scrollHeight;

    try {
        const url = (window.AGENT_CONFIG && window.AGENT_CONFIG.endpoints && window.AGENT_CONFIG.endpoints.fileChatAsk)
            || '/api/v1/agent/ingestion/chat/ask-file';

        let targetDatasetId = activeFileChatContext.datasetId;
        if (!targetDatasetId && typeof currentDecisionDatasetId !== 'undefined' && currentDecisionDatasetId) {
            targetDatasetId = currentDecisionDatasetId;
        }

        const payload = {
            question: question,
            job_id: activeFileChatContext.jobId,
            dataset_id: targetDatasetId,
            file_path: activeFileChatContext.filePath,
            history: fileChatHistory.slice(-6)
        };

        const resp = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        const resJson = await resp.json();
        if (typing) typing.style.display = 'none';

        if (resJson.status === 'success' && resJson.data) {
            const data = resJson.data;
            appendFileChatMessage('assistant', data.answer, data.citations);
            fileChatHistory.push({ role: 'assistant', content: data.answer });

            if (data.suggested_questions && data.suggested_questions.length > 0) {
                renderFileChatSuggestions(data.suggested_questions);
            }
        } else {
            const errMsg = resJson.message || 'Mô hình AI chưa thể phản hồi lúc này.';
            appendFileChatMessage('assistant', `⚠️ **Lỗi**: ${errMsg}`);
        }
    } catch (err) {
        if (typing) typing.style.display = 'none';
        console.error('Lỗi gửi câu hỏi:', err);
        appendFileChatMessage('assistant', `⚠️ **Lỗi kết nối**: Không thể gửi câu hỏi tới máy chủ (${err.message}).`);
    } finally {
        if (sendBtn) sendBtn.disabled = false;
        if (input) input.focus();
        if (msgContainer) msgContainer.scrollTop = msgContainer.scrollHeight;
    }
}

function appendFileChatMessage(role, content, citations = []) {
    const container = document.getElementById('fileChatMessagesContainer');
    if (!container) return;

    const isUser = role === 'user';
    const msgDiv = document.createElement('div');
    msgDiv.className = `file-chat-msg ${isUser ? 'file-chat-msg-user' : 'file-chat-msg-ai'}`;

    const avatarDiv = document.createElement('div');
    avatarDiv.className = 'file-chat-msg-avatar';
    avatarDiv.innerHTML = isUser ? '<i class="fas fa-user"></i>' : '<i class="fas fa-robot"></i>';

    const bubbleDiv = document.createElement('div');
    bubbleDiv.className = 'file-chat-msg-bubble';

    const textDiv = document.createElement('div');
    textDiv.className = 'file-chat-msg-text';
    textDiv.innerHTML = isUser ? escapeHtml(content) : renderFileChatMarkdown(content);
    bubbleDiv.appendChild(textDiv);

    if (!isUser && citations && citations.length > 0) {
        const citeBox = document.createElement('div');
        citeBox.className = 'file-chat-citations';
        citeBox.innerHTML = '<div style="font-weight:700;margin-bottom:3px;"><i class="fas fa-quote-left"></i> Trích dẫn từ dữ liệu tệp:</div>';
        citations.forEach(c => {
            const item = document.createElement('div');
            item.className = 'file-chat-citation-item';
            const snip = typeof c === 'object' ? (c.snippet || JSON.stringify(c)) : String(c);
            item.innerText = `"${snip}"`;
            citeBox.appendChild(item);
        });
        bubbleDiv.appendChild(citeBox);
    }

    msgDiv.appendChild(avatarDiv);
    msgDiv.appendChild(bubbleDiv);
    container.appendChild(msgDiv);
    container.scrollTop = container.scrollHeight;
}

function clearFileChatHistory() {
    fileChatHistory = [];
    const container = document.getElementById('fileChatMessagesContainer');
    if (container) {
        container.innerHTML = `
            <div class="file-chat-msg file-chat-msg-ai">
                <div class="file-chat-msg-avatar"><i class="fas fa-robot"></i></div>
                <div class="file-chat-msg-bubble">
                    <div class="file-chat-msg-text">
                        Lịch sử hội thoại đã được đặt lại. Tôi là <strong>Chatbot tư vấn</strong>, sẵn sàng giải đáp bất kỳ câu hỏi nào về tệp dữ liệu <strong>${escapeHtml(activeFileChatContext.fileName || 'của bạn')}</strong>!
                    </div>
                </div>
            </div>
        `;
    }
    showToast('Đã xóa lịch sử trò chuyện.', 'info');
}

async function reloadCurrentFileChatContext() {
    if (typeof loadFileChatAvailableFiles === 'function') {
        await loadFileChatAvailableFiles();
    }
    if (activeFileChatContext.jobId || activeFileChatContext.datasetId || activeFileChatContext.filePath) {
        loadFileChatContext({ forceReload: true });
    }
}

/* ========================================================================== */
/* TAB: TÁC VỤ PHÒNG BAN (CLOSED-LOOP TASK RESOLUTION & PUBLIC REPLY)         */
/* ========================================================================== */

let currentTaskPage = 1;
let taskFilterDebounceTimeout = null;
let currentActiveTaskDetail = null;

function debounceTaskFilter() {
    clearTimeout(taskFilterDebounceTimeout);
    taskFilterDebounceTimeout = setTimeout(() => {
        loadTasks(1);
    }, 300);
}

async function loadTasks(page = 1, options = {}) {
    currentTaskPage = page;
    const tbody = document.getElementById('tasksTableBody');
    if (!tbody) return;

    if (!options.silent) {
        tbody.innerHTML = `
            <tr>
                <td colspan="8" style="text-align:center;padding:30px;color:var(--agent-text-muted);">
                    <i class="fas fa-spinner fa-spin"></i> Đang tải danh sách tác vụ phòng ban...
                </td>
            </tr>
        `;
    }

    const deptId = document.getElementById('taskFilterDept')?.value || '';
    const status = document.getElementById('taskFilterStatus')?.value || '';
    const search = document.getElementById('taskFilterSearch')?.value?.trim() || '';

    try {
        let url = `/api/v1/agent/tasks?page=${page}&limit=15`;
        if (deptId) url += `&department_id=${encodeURIComponent(deptId)}`;
        if (status) url += `&status=${encodeURIComponent(status)}`;

        const res = await fetch(url);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        if (data.status === 'success' && data.data) {
            let items = data.data.items || [];
            if (search) {
                const s = search.toLowerCase();
                items = items.filter(it => 
                    String(it.TaskID).includes(s) || 
                    (it.TaskTitle && it.TaskTitle.toLowerCase().includes(s)) ||
                    (it.TaskDescription && it.TaskDescription.toLowerCase().includes(s)) ||
                    (it.DepartmentName && it.DepartmentName.toLowerCase().includes(s))
                );
            }
            renderTasksTable(items, data.data.total, page, data.data.total_pages);
            updateTaskStatsSummary(items, data.data.total);
        } else {
            throw new Error(data.message || 'Lỗi khi lấy tác vụ');
        }
    } catch (err) {
        console.error('Lỗi khi tải danh sách tác vụ:', err);
        tbody.innerHTML = `
            <tr>
                <td colspan="8" style="text-align:center;padding:30px;color:#ef4444;">
                    <i class="fas fa-circle-exclamation"></i> Không thể nạp danh sách tác vụ: ${escapeHtml(err.message)}
                </td>
            </tr>
        `;
    }
}

function updateTaskStatsSummary(items, total) {
    let pending = 0, inProgress = 0, completed = 0;
    items.forEach(it => {
        if (it.Status === 'Pending') pending++;
        else if (it.Status === 'InProgress') inProgress++;
        else if (it.Status === 'Completed') completed++;
    });

    const totalEl = document.getElementById('taskStatTotal');
    const pendEl = document.getElementById('taskStatPending');
    const inProgEl = document.getElementById('taskStatInProgress');
    const compEl = document.getElementById('taskStatCompleted');
    const badgeEl = document.getElementById('tabTasksCountBadge');

    if (totalEl) totalEl.innerText = total || items.length;
    if (pendEl) pendEl.innerText = pending;
    if (inProgEl) inProgEl.innerText = inProgress;
    if (compEl) compEl.innerText = completed;
    if (badgeEl) badgeEl.innerText = total || items.length;
}

function renderTasksTable(items, total, page, totalPages) {
    const tbody = document.getElementById('tasksTableBody');
    if (!tbody) return;

    if (!items || items.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="8" style="text-align:center;padding:36px;color:var(--agent-text-muted);">
                    <i class="fas fa-clipboard-check" style="font-size:2rem;margin-bottom:8px;color:#cbd5e1;display:block;"></i>
                    Không có tác vụ nào phù hợp với bộ lọc hiện tại.
                </td>
            </tr>
        `;
        renderTasksPagination(0, page, 1);
        return;
    }

    let html = '';
    items.forEach(task => {
        const priorityColors = {
            'High': 'background:#fef2f2;color:#991b1b;border:1px solid #fecaca;',
            'Medium': 'background:#fffbeb;color:#92400e;border:1px solid #fde68a;',
            'Low': 'background:#f0fdf4;color:#166534;border:1px solid #bbf7d0;'
        };
        const statusColors = {
            'Pending': 'background:#fef3c7;color:#b45309;border:1px solid #fde68a;',
            'InProgress': 'background:#e0e7ff;color:#3730a3;border:1px solid #c7d2fe;',
            'Completed': 'background:#d1fae5;color:#065f46;border:1px solid #a7f3d0;',
            'Cancelled': 'background:#f1f5f9;color:#64748b;border:1px solid #e2e8f0;'
        };
        const statusLabels = {
            'Pending': 'Chờ xử lý',
            'InProgress': 'Đang xử lý',
            'Completed': 'Đã hoàn tất',
            'Cancelled': 'Đã hủy'
        };

        const priStyle = priorityColors[task.Priority] || priorityColors['Medium'];
        const statStyle = statusColors[task.Status] || statusColors['Pending'];
        const statLabel = statusLabels[task.Status] || task.Status;

        const assignee = task.AssigneeFullName || task.AssigneeUsername || '<span style="color:#94a3b8;font-style:italic;">Chưa phân công</span>';
        const createdDate = task.CreatedAt ? String(task.CreatedAt).split('.')[0].replace('T', ' ') : '--';

        const taskText = ((task.TaskTitle || '') + ' ' + (task.TaskDescription || '')).toLowerCase();
        const isCrisisRed = /công an|báo chí|phóng viên|thanh tra|kiện|tố cáo|lừa đảo|gian lận|bóc phốt|scandal|sai phạm|hối lộ|tiêu cực|đình công|tẩy chay|biểu tình|bạo lực|ngộ độc/i.test(taskText);
        const isCrisisYellow = isCrisisRed ? false : (task.Priority === 'High' || /hỏng|hư|bức xúc|chậm|chưa có|sai sót|thắc mắc|học phí/i.test(taskText));
        const crisisBadge = isCrisisRed ?
            `<span class="status-badge" style="background:#fee2e2;color:#991b1b;border:1px solid #fecaca;font-size:0.68rem;font-weight:700;"><i class="fas fa-triangle-exclamation"></i> Cấp 3 - Đỏ</span>` :
            (isCrisisYellow ?
                `<span class="status-badge" style="background:#fef3c7;color:#92400e;border:1px solid #fde68a;font-size:0.68rem;font-weight:700;"><i class="fas fa-circle-exclamation"></i> Cấp 2 - Vàng</span>` :
                `<span class="status-badge" style="background:#dcfce7;color:#166534;border:1px solid #bbf7d0;font-size:0.68rem;font-weight:700;"><i class="fas fa-shield-check"></i> Cấp 1 - Xanh</span>`);

        html += `
            <tr style="transition:background 0.15s ease;">
                <td style="font-weight:700;color:#0369a1;">#${task.TaskID}</td>
                <td>
                    <span class="status-badge" style="background:#e0f2fe;color:#0369a1;font-weight:600;font-size:0.75rem;">
                        ${escapeHtml(task.DepartmentName || task.DepartmentCode || 'Phòng ban')}
                    </span>
                </td>
                <td>
                    <div style="font-weight:700;color:#0f172a;margin-bottom:3px;font-size:0.86rem;">
                        ${escapeHtml(task.TaskTitle || 'Tác vụ điều phối')}
                    </div>
                    <div style="font-size:0.78rem;color:#475569;line-height:1.4;max-height:42px;overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;">
                        ${escapeHtml(task.TaskDescription || '')}
                    </div>
                </td>
                <td style="text-align:center;">
                    <div style="display:flex;flex-direction:column;gap:3px;align-items:center;">
                        <span class="status-badge" style="${priStyle}font-size:0.72rem;font-weight:700;">
                            ${escapeHtml(task.Priority || 'Medium')}
                        </span>
                        ${crisisBadge}
                    </div>
                </td>
                <td style="text-align:center;">
                    <span class="status-badge" style="${statStyle}font-size:0.72rem;font-weight:700;">
                        ${statLabel}
                    </span>
                </td>
                <td style="font-size:0.82rem;">${assignee}</td>
                <td style="font-size:0.75rem;color:#64748b;">${createdDate}</td>
                <td style="text-align:center;white-space:nowrap;">
                    <div style="display:inline-flex;gap:5px;align-items:center;justify-content:center;">
                        <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="openTaskDetailModal(${task.TaskID})" title="Xem chi tiết nội dung phản ánh">
                            <i class="fas fa-eye"></i>
                        </button>
                        <button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="openUpdateTaskStatusModal(${task.TaskID}, '${task.Status}')" title="Cập nhật tiến độ xử lý">
                            <i class="fas fa-pen-to-square"></i> Tiến độ
                        </button>
                        <button class="btn-agent btn-agent-primary btn-agent-sm" onclick="generateTaskPublicReply(${task.TaskID})" style="background:linear-gradient(135deg, #7c3aed 0%, #4f46e5 100%);border:none;padding:5px 9px;font-weight:600;display:inline-flex;align-items:center;gap:4px;" title="AI sinh phản hồi cho người học">
                            <i class="fas fa-sparkles"></i> Trả lời
                        </button>
                    </div>
                </td>
            </tr>
        `;
    });

    tbody.innerHTML = html;
    renderTasksPagination(total, page, totalPages);
}

function renderTasksPagination(total, page, totalPages) {
    const infoEl = document.getElementById('tasksPageInfo');
    const btnsEl = document.getElementById('tasksPageBtns');
    if (infoEl) infoEl.innerText = `Hiển thị trang ${page} / ${totalPages || 1} (Tổng: ${total} tác vụ)`;
    if (!btnsEl) return;

    if (totalPages <= 1) {
        btnsEl.innerHTML = '';
        return;
    }

    let btns = '';
    if (page > 1) {
        btns += `<button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="loadTasks(${page - 1})"><i class="fas fa-chevron-left"></i></button>`;
    }
    btns += `<span style="font-size:0.8rem;padding:4px 8px;font-weight:700;">${page}</span>`;
    if (page < totalPages) {
        btns += `<button class="btn-agent btn-agent-secondary btn-agent-sm" onclick="loadTasks(${page + 1})"><i class="fas fa-chevron-right"></i></button>`;
    }
    btnsEl.innerHTML = btns;
}

async function openTaskDetailModal(taskId) {
    try {
        const res = await fetch(`/api/v1/agent/tasks/${taskId}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        if (data.status === 'success' && data.data) {
            const task = data.data;
            currentActiveTaskDetail = task;

            document.getElementById('taskDetailIdTitle').innerText = `#${task.TaskID}`;
            document.getElementById('taskDetailTitle').innerText = task.TaskTitle || '--';
            document.getElementById('taskDetailDesc').innerText = task.TaskDescription || 'Không có mô tả chi tiết.';
            document.getElementById('taskDetailDeptBadge').innerText = task.DepartmentName || task.DepartmentCode || 'Phòng ban';
            document.getElementById('taskDetailPriorityBadge').innerText = `Ưu tiên: ${task.Priority || 'Medium'}`;
            document.getElementById('taskDetailStatusBadge').innerText = `Trạng thái: ${task.Status || 'Pending'}`;
            document.getElementById('taskDetailAssignee').innerText = task.AssigneeFullName || task.AssigneeUsername || 'Chưa phân công cán bộ phụ trách';
            document.getElementById('taskDetailCreatedAt').innerText = task.CreatedAt ? String(task.CreatedAt).split('.')[0].replace('T', ' ') : '--';

            openModal('taskDetailModal');
        }
    } catch (err) {
        console.error('Lỗi khi lấy chi tiết task:', err);
        showToast('Không thể lấy chi tiết tác vụ: ' + err.message, 'danger');
    }
}

function openUpdateStatusFromDetail() {
    if (currentActiveTaskDetail) {
        closeModal('taskDetailModal');
        openUpdateTaskStatusModal(currentActiveTaskDetail.TaskID, currentActiveTaskDetail.Status);
    }
}

function openReplyFromDetail() {
    if (currentActiveTaskDetail) {
        closeModal('taskDetailModal');
        generateTaskPublicReply(currentActiveTaskDetail.TaskID);
    }
}

function openUpdateTaskStatusModal(taskId, currentStatus) {
    document.getElementById('updateTaskStatusId').value = taskId;
    const sel = document.getElementById('updateTaskStatusSelect');
    if (sel && currentStatus) {
        sel.value = currentStatus === 'Pending' ? 'InProgress' : currentStatus;
    }
    document.getElementById('updateTaskStatusNote').value = '';
    openModal('updateTaskStatusModal');
}

async function submitUpdateTaskStatus() {
    const taskId = document.getElementById('updateTaskStatusId').value;
    const status = document.getElementById('updateTaskStatusSelect').value;
    const note = document.getElementById('updateTaskStatusNote').value.trim();

    if (!taskId || !status) return;

    try {
        const res = await fetch(`/api/v1/agent/tasks/${taskId}/status`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status, note })
        });
        const data = await res.json();
        if (data.status === 'success') {
            closeModal('updateTaskStatusModal');
            showToast(`Đã cập nhật trạng thái tác vụ #${taskId} sang '${status}' thành công!`, 'success');
            loadTasks(currentTaskPage, { silent: true });

            if (status === 'Completed') {
                setTimeout(() => {
                    generateTaskPublicReply(taskId, note);
                }, 400);
            }
        } else {
            throw new Error(data.message || 'Lỗi khi cập nhật trạng thái');
        }
    } catch (err) {
        console.error('Lỗi submit update task status:', err);
        showToast('Không thể cập nhật trạng thái: ' + err.message, 'danger');
    }
}

let taskReplyCandidateComments = [];

async function generateTaskPublicReply(taskId, optionalActionNote = '') {
    document.getElementById('taskReplyTaskId').value = taskId;
    const textarea = document.getElementById('taskReplyTextarea');
    const badge = document.getElementById('taskReplyModeBadge');
    textarea.value = 'AI Agent đang phân tích nội dung và soạn thảo câu trả lời phù hợp nhất cho người học...';
    badge.innerText = 'Đang xử lý...';
    openModal('taskReplyModal');

    // Tải song song danh sách bình luận mục tiêu, trạng thái kênh MXH & lịch sử xuất bản
    loadTaskReplyTargetsAndHistory(taskId);

    try {
        const res = await fetch(`/api/v1/agent/tasks/${taskId}/generate-reply`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action_note: optionalActionNote })
        });
        const data = await res.json();
        if (data.status === 'success' && data.data) {
            textarea.value = data.data.reply_text;
            const modeText = data.data.mode === 'ai' ? 'Gemini AI' : 'Template Chuẩn';
            const crisisCode = data.data.crisis_code || 'Cấp 2 - Vàng';
            const crisisTone = data.data.crisis_tone || 'Cầu thị & Trách nhiệm';
            const crisisInput = document.getElementById('taskReplyCrisisCode');
            if (crisisInput) crisisInput.value = crisisCode;
            badge.innerHTML = `<span style="font-weight:700;">${escapeHtml(crisisCode)}</span> • ${modeText} • <em>${escapeHtml(crisisTone)}</em>`;
            badge.style.background = crisisCode.includes('Cấp 3') ? '#fee2e2' : (crisisCode.includes('Cấp 2') ? '#fef3c7' : '#dcfce7');
            badge.style.color = crisisCode.includes('Cấp 3') ? '#991b1b' : (crisisCode.includes('Cấp 2') ? '#92400e' : '#166534');
        } else {
            throw new Error(data.message || 'Không thể sinh câu trả lời');
        }
    } catch (err) {
        console.error('Lỗi khi sinh câu trả lời:', err);
        textarea.value = 'Có lỗi xảy ra khi gọi AI sinh câu trả lời. Vui lòng bấm "Tạo lại" để thử lại.';
        badge.innerText = 'Lỗi';
    }
}

async function loadTaskReplyTargetsAndHistory(taskId) {
    const selectEl = document.getElementById('taskReplyTargetCommentSelect');
    const historyBox = document.getElementById('taskReplyPublishHistoryBox');
    const badgesEl = document.getElementById('taskReplyChannelBadges');

    if (selectEl) selectEl.innerHTML = '<option value="">-- Đang tải bình luận mục tiêu... --</option>';

    try {
        const res = await fetch(`/api/v1/agent/tasks/${taskId}/reply-targets`);
        const json = await res.json();
        if (json.status !== 'success' || !json.data) return;

        const { comments = [], publishes = [], connections = {} } = json.data;
        taskReplyCandidateComments = comments;

        // 1. Hiển thị trạng thái kết nối Facebook Fanpage Chính Chủ & Sandbox
        if (badgesEl) {
            const fbOk = connections.facebook && connections.facebook.connected;
            const fbName = (connections.facebook && connections.facebook.page_id) ? ` (Page #${escapeHtml(connections.facebook.page_id)})` : '';
            badgesEl.innerHTML = `
                <span class="status-badge" style="background:${fbOk ? '#dcfce7' : '#fef3c7'};color:${fbOk ? '#166534' : '#92400e'};font-size:0.73rem;">
                    <i class="fab fa-facebook" style="color:${fbOk ? '#1d4ed8' : '#b45309'};"></i> Facebook Fanpage: ${fbOk ? 'Đã kết nối Graph API' + fbName : 'Chưa có Token'}
                </span>
                <span class="status-badge" style="background:#e0f2fe;color:#0369a1;font-size:0.73rem;">
                    <i class="fas fa-flask"></i> Sandbox: Sẵn sàng
                </span>
            `;
        }

        // 2. Điền danh sách bình luận gốc mục tiêu
        if (selectEl) {
            if (!comments.length) {
                selectEl.innerHTML = '<option value="">-- Không tìm thấy bình luận gắn kèm (có thể nhập External Comment ID thủ công) --</option>';
            } else {
                selectEl.innerHTML = '<option value="">-- Chọn bình luận người học cần trả lời --</option>';
                comments.forEach(c => {
                    const opt = document.createElement('option');
                    opt.value = String(c.CommentID);
                    const sentIcon = c.Sentiment === 'Negative' ? '🔴' : (c.Sentiment === 'Positive' ? '🟢' : '⚪');
                    const snippet = (c.CommentText || '').replace(/\s+/g, ' ').slice(0, 70);
                    const extTag = c.ExternalCommentID ? ` [ID: ${String(c.ExternalCommentID).slice(0, 14)}]` : '';
                    opt.textContent = `${sentIcon} [${c.SourceType || 'MXH'}] ${c.AuthorName || 'Ẩn danh'}: "${snippet}"${extTag}`;
                    selectEl.appendChild(opt);
                });
                // Tự động chọn bình luận tiêu cực đầu tiên
                selectEl.value = String(comments[0].CommentID);
                onTaskReplyTargetCommentChanged();
            }
        }

        // 3. Hiển thị lịch sử gửi duyệt & xuất bản trực tiếp của tác vụ
        if (historyBox) {
            if (!publishes.length) {
                historyBox.innerHTML = '<div style="color:#94a3b8;font-style:italic;">Chưa có yêu cầu xuất bản trực tiếp nào cho tác vụ này.</div>';
            } else {
                historyBox.innerHTML = publishes.map(p => {
                    const st = p.Status || 'PendingApproval';
                    let stStyle = 'background:#fef3c7;color:#92400e;';
                    let stLabel = 'Chờ duyệt 4 mắt';
                    if (st === 'Approved') { stStyle = 'background:#dbeafe;color:#1e40af;'; stLabel = 'Đã duyệt — Sẵn sàng đăng'; }
                    else if (st === 'Published') { stStyle = 'background:#dcfce7;color:#166534;'; stLabel = 'Đã đăng trực tiếp lên MXH'; }
                    else if (st === 'Failed') { stStyle = 'background:#fee2e2;color:#991b1b;'; stLabel = 'Lỗi khi đăng (có thể thử lại)'; }
                    else if (st === 'Rejected') { stStyle = 'background:#fee2e2;color:#991b1b;'; stLabel = 'Bị từ chối'; }

                    const canExecute = (st === 'Approved' || st === 'Failed');
                    const hasLiveLink = (st === 'Published' && p.PublishedUrl && p.PublishedUrl.startsWith('http'));
                    const safeUrl = hasLiveLink ? escapeHtml(p.PublishedUrl) : '';

                    return `
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:8px 10px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;margin-bottom:6px;flex-wrap:wrap;">
                            <div style="flex:1;min-width:220px;">
                                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                                    <strong>#${p.PublishID}</strong>
                                    <span class="status-badge" style="background:#e0e7ff;color:#3730a3;font-size:0.7rem;">${escapeHtml(p.Platform)}</span>
                                    <span class="status-badge" style="${stStyle}font-size:0.7rem;">${stLabel}</span>
                                    ${p.ApprovalID ? `<span style="font-size:0.72rem;color:#64748b;">Phiếu duyệt #${p.ApprovalID}</span>` : ''}
                                </div>
                                ${p.PublishedReplyID ? `<div style="font-size:0.73rem;color:#047857;margin-top:3px;">Reply ID: <code>${escapeHtml(p.PublishedReplyID)}</code></div>` : ''}
                                ${p.ErrorMessage ? `<div style="font-size:0.73rem;color:#dc2626;margin-top:3px;">${escapeHtml(p.ErrorMessage)}</div>` : ''}
                            </div>
                            <div style="display:flex;gap:6px;align-items:center;">
                                ${canExecute ? `
                                    <button type="button" class="btn-agent btn-agent-sm" onclick="executeSocialReplyPublish(${p.PublishID}, this)" style="background:#059669;color:#fff;border:none;font-size:0.74rem;padding:4px 10px;font-weight:700;">
                                        <i class="fas fa-rocket"></i> Đăng trực tiếp
                                    </button>
                                ` : ''}
                                ${hasLiveLink ? `
                                    <a href="${safeUrl}" target="_blank" rel="noopener noreferrer" class="btn-agent btn-agent-secondary btn-agent-sm" style="font-size:0.74rem;padding:4px 9px;text-decoration:none;color:#0369a1;">
                                        <i class="fas fa-up-right-from-square"></i> Xem trên MXH
                                    </a>
                                ` : ''}
                            </div>
                        </div>
                    `;
                }).join('');
            }
        }
    } catch (err) {
        console.error('Lỗi tải reply targets:', err);
    }
}

function refreshTaskReplyTargetsAndHistory() {
    const taskId = document.getElementById('taskReplyTaskId')?.value;
    if (taskId) loadTaskReplyTargetsAndHistory(taskId);
}

function onTaskReplyTargetCommentChanged() {
    const selectedId = document.getElementById('taskReplyTargetCommentSelect')?.value;
    const extIdInput = document.getElementById('taskReplyExternalCommentId');
    const urlInput = document.getElementById('taskReplyTargetUrl');
    const platSelect = document.getElementById('taskReplyPlatformSelect');
    const c = taskReplyCandidateComments.find(item => String(item.CommentID) === String(selectedId));
    if (!c) return;

    if (extIdInput) extIdInput.value = c.ExternalCommentID || '';
    if (urlInput) urlInput.value = c.PostUrl || '';
    if (platSelect) {
        const src = String(c.SourceType || '').toLowerCase();
        const postUrl = String(c.PostUrl || '').toLowerCase();
        const hasFbExtId = Boolean(c.ExternalCommentID && String(c.ExternalCommentID).includes('_'));
        if (src.includes('facebook') || postUrl.includes('facebook.com') || hasFbExtId) {
            platSelect.value = 'Facebook';
        } else {
            platSelect.value = 'Sandbox';
        }
    }
}

function toggleFbPublishConfigBox() {
    const box = document.getElementById('taskReplyFbConfigBox');
    if (!box) return;
    box.style.display = (box.style.display === 'none' || !box.style.display) ? 'block' : 'none';
}

async function saveFacebookPublishConfig() {
    const pageId = document.getElementById('fbConfigPageId')?.value?.trim() || '';
    const pageToken = document.getElementById('fbConfigPageToken')?.value?.trim() || '';
    if (!pageToken) {
        showToast('Vui lòng nhập Facebook Page Access Token.', 'warning');
        return;
    }
    try {
        const res = await fetch('/api/v1/agent/social-publish/facebook-config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ page_id: pageId, page_access_token: pageToken })
        });
        const data = await res.json();
        if (data.status === 'success') {
            showToast(data.message || 'Đã lưu Facebook Page Token!', 'success');
            const tokInput = document.getElementById('fbConfigPageToken');
            if (tokInput) tokInput.value = '';
            toggleFbPublishConfigBox();
            refreshTaskReplyTargetsAndHistory();
        } else {
            showToast(data.message || 'Không thể lưu cấu hình Facebook.', 'error');
        }
    } catch (err) {
        showToast('Lỗi kết nối khi lưu cấu hình Facebook.', 'error');
    }
}

async function submitSocialReplyForApproval() {
    const taskId = document.getElementById('taskReplyTaskId')?.value;
    const replyText = document.getElementById('taskReplyTextarea')?.value?.trim() || '';
    const platform = document.getElementById('taskReplyPlatformSelect')?.value || 'Sandbox';
    const commentId = document.getElementById('taskReplyTargetCommentSelect')?.value || null;
    const extCommentId = document.getElementById('taskReplyExternalCommentId')?.value?.trim() || null;
    const targetUrl = document.getElementById('taskReplyTargetUrl')?.value?.trim() || null;
    const crisisLevel = document.getElementById('taskReplyCrisisCode')?.value || 'Cấp 1 - Xanh';
    const btn = document.getElementById('btnSubmitSocialReplyApproval');

    if (!taskId || !replyText) {
        showToast('Nội dung câu trả lời không được để trống.', 'warning');
        return;
    }

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang gửi duyệt 4 mắt...';
    }

    try {
        const res = await fetch(`/api/v1/agent/tasks/${taskId}/reply/submit-approval`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                reply_text: replyText,
                platform: platform,
                comment_id: commentId ? Number(commentId) : null,
                external_comment_id: extCommentId,
                target_url: targetUrl,
                crisis_level: crisisLevel
            })
        });
        const data = await res.json();
        if (data.status === 'success') {
            showToast(data.message || 'Đã gửi bản thảo trả lời sang Trung tâm Kiểm duyệt 4 mắt!', 'success');
            await loadTaskReplyTargetsAndHistory(taskId);
            if (typeof loadApprovals === 'function') loadApprovals(1);
            if (typeof loadDashboardStats === 'function') loadDashboardStats();
        } else {
            showToast(data.message || 'Không thể gửi duyệt phản hồi MXH.', 'error');
        }
    } catch (err) {
        console.error('Lỗi gửi duyệt trả lời MXH:', err);
        showToast('Lỗi kết nối máy chủ khi gửi duyệt phản hồi MXH.', 'error');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="fas fa-paper-plane"></i> Gửi Duyệt 4 Mắt & Đăng MXH';
        }
    }
}

async function executeSocialReplyPublish(publishId, triggerBtn = null) {
    if (!publishId) return;
    const origHtml = triggerBtn ? triggerBtn.innerHTML : '';
    if (triggerBtn) {
        triggerBtn.disabled = true;
        triggerBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Đang đăng...';
    }
    try {
        const res = await fetch(`/api/v1/agent/reply-publishes/${publishId}/execute`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });
        const data = await res.json();
        if (data.status === 'success') {
            const d = data.data || {};
            const liveUrl = d.published_url && d.published_url.startsWith('http') ? d.published_url : '';
            showToast(
                `${data.message || 'Đã đăng câu trả lời trực tiếp lên MXH!'}${d.published_reply_id ? ` (ID: ${d.published_reply_id})` : ''}`,
                'success'
            );
            refreshTaskReplyTargetsAndHistory();
            if (typeof loadApprovals === 'function') loadApprovals(1);
            if (typeof loadAuditLogs === 'function') loadAuditLogs(1);
            if (liveUrl) {
                console.info('[SocialReplyPublisher] Live URL:', liveUrl);
            }
        } else {
            showToast(data.message || 'Không thể đăng bình luận lên MXH.', 'error');
            refreshTaskReplyTargetsAndHistory();
        }
    } catch (err) {
        console.error('Lỗi thực thi đăng MXH:', err);
        showToast('Lỗi kết nối khi đăng bình luận lên MXH.', 'error');
    } finally {
        if (triggerBtn) {
            triggerBtn.disabled = false;
            triggerBtn.innerHTML = origHtml;
        }
    }
}

async function regenerateTaskReply() {
    const taskId = document.getElementById('taskReplyTaskId').value;
    const note = document.getElementById('taskReplyCustomNote')?.value?.trim() || '';
    if (taskId) {
        await generateTaskPublicReply(taskId, note);
    }
}

function copyTaskReplyToClipboard() {
    const textarea = document.getElementById('taskReplyTextarea');
    if (!textarea || !textarea.value) return;

    navigator.clipboard.writeText(textarea.value).then(() => {
        showToast('Đã sao chép phản hồi vào bộ nhớ tạm!', 'success');
    }).catch(err => {
        console.error('Lỗi copy:', err);
        textarea.select();
        document.execCommand('copy');
        showToast('Đã sao chép phản hồi!', 'success');
    });
}

// Kiểm tra thông báo sau khi hoàn tất YouTube OAuth 2.0 callback
(function checkYoutubeOAuthNotice() {
    try {
        const params = new URLSearchParams(window.location.search);
        if (params.get('youtube_connected') === '1') {
            setTimeout(() => {
                if (typeof showToast === 'function') {
                    showToast('Đã kết nối kênh YouTube OAuth 2.0 thành công! AI Agent sẵn sàng trả lời trực tiếp bình luận YouTube.', 'success');
                }
            }, 600);
        } else if (params.get('youtube_oauth_error')) {
            setTimeout(() => {
                if (typeof showToast === 'function') {
                    showToast(`Kết nối YouTube OAuth bị hủy/lỗi: ${params.get('youtube_oauth_error')}`, 'warning');
                }
            }, 600);
        }
    } catch (_e) {}
})();

// Global binding cho inline handlers
window.openTaskDetailModal = openTaskDetailModal;
window.openUpdateTaskStatusModal = openUpdateTaskStatusModal;
window.generateTaskPublicReply = generateTaskPublicReply;
window.loadTaskReplyTargetsAndHistory = loadTaskReplyTargetsAndHistory;
window.refreshTaskReplyTargetsAndHistory = refreshTaskReplyTargetsAndHistory;
window.onTaskReplyTargetCommentChanged = onTaskReplyTargetCommentChanged;
window.toggleFbPublishConfigBox = toggleFbPublishConfigBox;
window.saveFacebookPublishConfig = saveFacebookPublishConfig;
window.submitSocialReplyForApproval = submitSocialReplyForApproval;
window.executeSocialReplyPublish = executeSocialReplyPublish;
window.openUpdateStatusFromDetail = openUpdateStatusFromDetail;
window.openReplyFromDetail = openReplyFromDetail;
window.submitUpdateTaskStatus = submitUpdateTaskStatus;
window.regenerateTaskReply = regenerateTaskReply;
window.copyTaskReplyToClipboard = copyTaskReplyToClipboard;
window.debounceTaskFilter = debounceTaskFilter;
window.loadTasks = loadTasks;
window.openExecutiveReportModal = openExecutiveReportModal;
window.printExecutiveReport = printExecutiveReport;
window.copyExecutiveReportToClipboard = copyExecutiveReportToClipboard;

// ---- XSS protection helper (use for any DB text placed inside innerHTML) ----
function adminEscape(v) {
    return String(v == null ? '' : v)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// ==========================================
// 👑 ADMIN DASHBOARD LOGIC (admin.js) - CLEANED & OPTIMIZED
// ==========================================

// Global Variables
const chartRegistry = {
    dashboardLine: null,
    dashboardDoughnut: null,
    analyticsUser: null,
    analyticsDownload: null
};

let allGalleryImages = [];

// ==========================================
// 🌓 DARK MODE TOGGLE
// ==========================================
(function initDarkMode() {
    const darkModeToggle = document.getElementById('darkModeToggle');
    const html = document.documentElement;
    // Unified Editorial Warm Minimal Emerald light theme across admin portal
    html.classList.remove('dark');
    try { localStorage.setItem('theme', 'light'); } catch (e) {}

    if (darkModeToggle) {
        darkModeToggle.addEventListener('click', () => {
            html.classList.remove('dark');
        });
    }
})();

// ==========================================
// 📱 SIDEBAR TOGGLE
// ==========================================
(function initSidebar() {
    const sidebarToggle = document.getElementById('sidebarToggle');
    const sidebar = document.getElementById('sidebar');
    const sidebarOverlay = document.getElementById('sidebarOverlay');

    if (sidebarToggle && sidebar) {
        sidebarToggle.addEventListener('click', () => {
            sidebar.classList.toggle('-translate-x-full');
            if (sidebarOverlay) sidebarOverlay.classList.toggle('hidden');
        });
    }

    if (sidebarOverlay) {
        sidebarOverlay.addEventListener('click', () => {
            sidebar.classList.add('-translate-x-full');
            sidebarOverlay.classList.add('hidden');
        });
    }
})();

// ==========================================
// 🧭 NAVIGATION & TAB SWITCHING
// ==========================================
function switchTab(targetHref) {
    const navItems = document.querySelectorAll('.nav-item');
    const contentSections = document.querySelectorAll('.content-section');

    // Reset all nav items
    navItems.forEach(nav => {
        nav.classList.remove('active', 'bg-blue-50', 'dark:bg-gray-800', 'text-blue-600', 'dark:text-blue-400');
        nav.classList.add('text-gray-600', 'dark:text-gray-400', 'hover:bg-gray-100', 'dark:hover:bg-gray-800');
    });

    // Hide all sections
    contentSections.forEach(section => section.classList.add('hidden'));

    // Activate current nav
    const activeNav = document.querySelector(`.nav-item[href="${targetHref}"]`);
    if (activeNav) {
        activeNav.classList.remove('text-gray-600', 'dark:text-gray-400', 'hover:bg-gray-100', 'dark:hover:bg-gray-800');
        activeNav.classList.add('active', 'bg-blue-50', 'dark:bg-gray-800', 'text-blue-600', 'dark:text-blue-400');
    }

    // Show current section
    const targetId = targetHref.substring(1) + '-section';
    const targetSection = document.getElementById(targetId);
    if (targetSection) targetSection.classList.remove('hidden');

    // Save state
    localStorage.setItem('activeAdminTab', targetHref);

    // Load section-specific data
    if (targetHref === '#dashboard') {
        setTimeout(initDashboardCharts, 100);
    } else if (targetHref === '#analytics') {
        setTimeout(renderAnalyticsCharts, 100);
    } else if (targetHref === '#gallery') {
        loadGalleryImages();
    } else if (targetHref === '#settings') {
        loadSettings();
    }
}

// Navigation click handlers
document.querySelectorAll('.nav-item').forEach(item => {
    item.addEventListener('click', (e) => {
        e.preventDefault();
        const targetHref = item.getAttribute('href');
        switchTab(targetHref);

        // Close sidebar on mobile
        if (window.innerWidth < 1024) {
            document.getElementById('sidebar')?.classList.add('-translate-x-full');
            document.getElementById('sidebarOverlay')?.classList.add('hidden');
        }
    });
});

// Load last active tab on page load
document.addEventListener('DOMContentLoaded', () => {
    const lastTab = localStorage.getItem('activeAdminTab') || '#dashboard';
    switchTab(lastTab);
    loadSettings();
    initRealtimeMaintenanceToggle();
});

// ==========================================
// 👤 PROFILE DROPDOWN
// ==========================================
(function initProfileDropdown() {
    const profileBtn = document.getElementById('profileDropdown');
    const profileMenu = document.getElementById('profileMenu');

    if (profileBtn && profileMenu) {
        profileBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            profileMenu.classList.toggle('hidden');
        });

        document.addEventListener('click', (e) => {
            if (!profileBtn.contains(e.target) && !profileMenu.contains(e.target)) {
                profileMenu.classList.add('hidden');
            }
        });
    }
})();

// ==========================================
// 📊 DASHBOARD CHARTS
// ==========================================
async function initDashboardCharts() {
    const ctxGrowth = document.getElementById('userGrowthChart');
    const ctxUsage = document.getElementById('templateUsageChart');

    if (!ctxGrowth || !ctxUsage) return;

    try {
        const res = await fetch('/api/admin/analytics');
        const data = await res.json();
        
        const isDark = document.documentElement.classList.contains('dark');
        const textColor = isDark ? '#cbd5e1' : '#4b5563';

        // User Growth Chart
        if (chartRegistry.dashboardLine) chartRegistry.dashboardLine.destroy();
        
        chartRegistry.dashboardLine = new Chart(ctxGrowth, {
            type: 'line',
            data: {
                labels: data.user_growth.labels,
                datasets: [{
                    label: 'New Users',
                    data: data.user_growth.data,
                    borderColor: '#0F766E',
                    backgroundColor: 'rgba(15, 118, 110, 0.12)',
                    borderWidth: 2,
                    fill: true,
                    tension: 0.4,
                    pointRadius: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: { 
                    y: { beginAtZero: true, ticks: { color: textColor } },
                    x: { ticks: { color: textColor } }
                }
            }
        });

        // Template Usage Chart
        if (chartRegistry.dashboardDoughnut) chartRegistry.dashboardDoughnut.destroy();

        const generateColors = (count) => {
            const ramp = ['#0F766E', '#334155', '#525252', '#737373', '#A3A3A3', '#D4D4D4'];
            const colors = [];
            for (let i = 0; i < count; i++) {
                colors.push(ramp[i % ramp.length]);
            }
            return colors;
        };

        chartRegistry.dashboardDoughnut = new Chart(ctxUsage, {
            type: 'doughnut',
            data: {
                labels: data.template_usage.labels,
                datasets: [{
                    data: data.template_usage.data,
                    backgroundColor: generateColors(data.template_usage.data.length),
                    borderWidth: 2,
                    borderColor: '#FFFFFF',
                    hoverOffset: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { 
                    legend: { 
                        position: 'right', 
                        labels: { 
                            color: textColor,
                            boxWidth: 12,
                            font: { size: 11 }
                        } 
                    } 
                },
                cutout: '60%'
            }
        });

    } catch (error) {
        console.error("Dashboard Chart Error:", error);
    }
}

// ==========================================
// 📊 ANALYTICS CHARTS
// ==========================================
async function renderAnalyticsCharts() {
    const ctxUser = document.getElementById('analyticsUserChart');
    const ctxDownload = document.getElementById('analyticsDownloadChart');

    if (!ctxUser || !ctxDownload) return;

    try {
        const response = await fetch('/api/admin/analytics');
        const data = await response.json();
        
        const isDark = document.documentElement.classList.contains('dark');
        const textColor = isDark ? '#e5e7eb' : '#374151';

        // User Growth Chart (Bar)
        if (chartRegistry.analyticsUser) chartRegistry.analyticsUser.destroy();
        
        chartRegistry.analyticsUser = new Chart(ctxUser, {
            type: 'bar',
            data: {
                labels: data.user_growth.labels,
                datasets: [{
                    label: 'Active Users',
                    data: data.user_growth.data,
                    backgroundColor: '#0F766E',
                    borderRadius: 5
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: { beginAtZero: true, ticks: { color: textColor } },
                    x: { ticks: { color: textColor } }
                },
                plugins: { legend: { labels: { color: textColor } } }
            }
        });

        // Downloads Trend Chart (Line)
        if (chartRegistry.analyticsDownload) chartRegistry.analyticsDownload.destroy();

        chartRegistry.analyticsDownload = new Chart(ctxDownload, {
            type: 'line',
            data: {
                labels: data.downloads_trend.labels || [],
                datasets: [{
                    label: 'Downloads',
                    data: data.downloads_trend.data || [],
                    borderColor: '#10b981',
                    backgroundColor: 'rgba(16, 185, 129, 0.1)',
                    fill: true,
                    tension: 0.4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: { beginAtZero: true, ticks: { color: textColor } },
                    x: { ticks: { color: textColor } }
                },
                plugins: { legend: { labels: { color: textColor } } }
            }
        });

    } catch (error) {
        console.error("Analytics Chart Error:", error);
    }
}

// ==========================================
// 👥 USER MANAGEMENT
// ==========================================

// Search Users
function searchUsers() {
    const input = document.getElementById('userSearch');
    const filter = input.value.toLowerCase();
    const table = document.getElementById('usersTable');
    const rows = table.getElementsByTagName('tr');
    let hasResults = false;

    for (let i = 1; i < rows.length; i++) {
        const nameCol = rows[i].querySelector('.user-name');
        const emailCol = rows[i].querySelector('.user-email');
        
        if (nameCol || emailCol) {
            const nameText = nameCol?.textContent || nameCol?.innerText || '';
            const emailText = emailCol?.textContent || emailCol?.innerText || '';

            if (nameText.toLowerCase().indexOf(filter) > -1 || emailText.toLowerCase().indexOf(filter) > -1) {
                rows[i].style.display = "";
                hasResults = true;
            } else {
                rows[i].style.display = "none";
            }
        }
    }

    const noMsg = document.getElementById('noUsersFound');
    if (noMsg) {
        noMsg.style.display = hasResults ? "none" : "block";
    }
}

// Add User Modal
function openAddUserModal() {
    document.getElementById('addUserModal').classList.remove('hidden');
}

async function handleAddUser(e) {
    e.preventDefault();
    const name = document.getElementById('newUserName').value;
    const email = document.getElementById('newUserEmail').value;
    const password = document.getElementById('newUserPass').value;

    const res = await fetch('/api/admin/add-user', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, email, password })
    });

    const data = await res.json();
    if(data.success) {
        alert('User Created Successfully!');
        location.reload();
    } else {
        alert('Error: ' + data.message);
    }
}

// Edit User
function openEditUserModal(id, name, email, plan) {
    document.getElementById('editUserId').value = id;
    document.getElementById('editUserName').value = name;
    document.getElementById('editUserEmail').value = email;
    document.getElementById('editUserPlan').value = plan;
    document.getElementById('editUserModal').classList.remove('hidden');
}

async function handleEditUser(e) {
    e.preventDefault();
    const id = document.getElementById('editUserId').value;
    const name = document.getElementById('editUserName').value;
    const email = document.getElementById('editUserEmail').value;
    const plan = document.getElementById('editUserPlan').value;

    const res = await fetch('/api/admin/edit-user', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: id, name, email, plan })
    });

    const data = await res.json();
    if(data.success) {
        alert('User Updated Successfully!');
        location.reload();
    } else {
        alert('Update Failed: ' + data.message);
    }
}

// Delete User
async function deleteUser(userId) {
    if(!confirm("Are you sure you want to DELETE this user permanently?")) return;

    const res = await fetch(`/api/admin/delete-user/${userId}`, { method: 'DELETE' });
    const data = await res.json();
    
    if(data.success) {
        location.reload();
    } else {
        alert("Failed to delete user.");
    }
}

// Reset Password
function openResetModal(userId, userName) {
    document.getElementById('resetUserId').value = userId;
    document.getElementById('resetUserName').innerText = userName;
    document.getElementById('newResetPass').value = '';
    document.getElementById('resetPassModal').classList.remove('hidden');
}

async function confirmResetPass() {
    const userId = document.getElementById('resetUserId').value;
    const newPass = document.getElementById('newResetPass').value;

    if(!newPass) { 
        alert("Please enter a password"); 
        return; 
    }

    const res = await fetch('/api/admin/reset-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId, new_password: newPass })
    });

    const data = await res.json();
    if(data.success) {
        alert("Password Updated!");
        document.getElementById('resetPassModal').classList.add('hidden');
    } else {
        alert("Error updating password.");
    }
}

// Toggle User Status
async function toggleUserStatus(userId) {
    if(!confirm("Change user status?")) return;
    const res = await fetch(`/api/admin/toggle-user-status/${userId}`, { method: 'POST' });
    if(res.ok) location.reload();
}

// ==========================================
// 👤 USER DETAIL VIEW
// ==========================================
// async function openUserDetail(userId) {
//     document.getElementById('users-section').classList.add('hidden');
//     document.getElementById('user-detail-view').classList.remove('hidden');

//     try {
//         const res = await fetch(`/api/admin/user-details/${userId}`);
//         const data = await res.json();

//         if(data.success) {
//             const user = data.user;

//             // Basic Info
//             document.getElementById('detailUserName').innerText = user.full_name || 'No Name';
//             document.getElementById('detailUserEmail').innerText = user.email || 'No Email';
//             document.getElementById('detailResumeCount').innerText = user.resume_count || 0;
//             document.getElementById('detailPlanBadge').innerText = user.plan_type || 'Free';
//             document.getElementById('detailCreditsBadge').innerText = user.ai_credits || 0;
//             document.getElementById('detailJoinedAt').innerText = new Date(user.joined_at).toDateString();
//             document.getElementById('detailLastActive').innerText = new Date(user.last_active).toDateString();

//             // Manage Form
//             document.getElementById('manageUserId').value = user.id;
//             document.getElementById('managePlan').value = user.plan_type;
//             document.getElementById('manageCredits').value = user.ai_credits;

//             // Status Badge
//             const statusBadge = document.getElementById('detailUserStatus');
//             statusBadge.innerText = user.status;
//             statusBadge.className = user.status === 'Active' 
//                 ? "px-3 py-1 rounded-full text-xs font-bold bg-green-100 text-green-600"
//                 : "px-3 py-1 rounded-full text-xs font-bold bg-red-100 text-red-600";

//             // User Documents
//             const docContainer = document.getElementById('detailUserDocs');
//             docContainer.innerHTML = '';

//             if (user.saved_docs && user.saved_docs.length > 0) {
//                 user.saved_docs.forEach(doc => {
//                     const date = new Date(doc.updated_at).toLocaleDateString();
//                     docContainer.innerHTML += `
//                         <div class="flex items-center justify-between p-3 bg-gray-50 dark:bg-slate-900 rounded-lg border border-gray-100 dark:border-gray-700">
//                             <div class="flex items-center space-x-3">
//                                 <div class="w-10 h-10 rounded bg-blue-100 dark:bg-blue-900/30 flex items-center justify-center text-blue-600">
//                                     <i class="fas fa-file-alt"></i>
//                                 </div>
//                                 <div>
//                                     <div class="text-sm font-bold text-gray-900 dark:text-white">${doc.title || 'Untitled'}</div>
//                                     <div class="text-xs text-gray-500">${doc.template_name} • ${date}</div>
//                                 </div>
//                             </div>
//                             <a href="/builder?id=${doc.id}" target="_blank" class="text-blue-500 hover:text-blue-700 text-sm font-medium">
//                                 Open <i class="fas fa-external-link-alt ml-1"></i>
//                             </a>
//                         </div>
//                     `;
//                 });
//             } else {
//                 docContainer.innerHTML = '<p class="text-sm text-gray-500 text-center py-4 border border-dashed rounded-lg">No saved documents found.</p>';
//             }

//             // 🟢 NEW: Populate Purchased Premium Templates
//             const purchaseContainer = document.getElementById('detailUserPurchases');
//             if (purchaseContainer) {
//                 purchaseContainer.innerHTML = '';

//                 if (user.purchases && user.purchases.length > 0) {
//                     user.purchases.forEach(p => {
//                         const isLifetime = p.access_type === 'lifetime';
//                         const badgeClass = isLifetime ? 'bg-purple-100 text-purple-600 border-purple-200' : 'bg-orange-100 text-orange-600 border-orange-200';
//                         const badgeIcon = isLifetime ? 'fa-infinity' : 'fa-file-export';
//                         const date = p.purchase_date ? new Date(p.purchase_date).toLocaleDateString() : 'Recently';

//                         purchaseContainer.innerHTML += `
//                             <div class="flex items-center justify-between p-3 bg-gray-50 dark:bg-slate-900 rounded-lg border border-gray-100 dark:border-gray-700 hover:shadow-md transition-all group mt-2">
//                                 <div class="flex items-center space-x-3">
//                                     <div class="w-10 h-10 rounded-lg bg-gradient-to-br from-yellow-400 to-orange-500 flex items-center justify-center text-white shadow-sm group-hover:scale-110 transition-transform">
//                                         <i class="fas fa-crown"></i>
//                                     </div>
//                                     <div>
//                                         <div class="text-sm font-bold text-gray-900 dark:text-white capitalize">${p.template_name}</div>
//                                         <div class="text-[10px] text-gray-500 font-mono">Date: ${date}</div>
//                                     </div>
//                                 </div>
//                                 <span class="px-2.5 py-1 text-[10px] font-bold rounded-md border uppercase tracking-wide ${badgeClass}">
//                                     <i class="fas ${badgeIcon} mr-1"></i> ${p.access_type || 'Single'}
//                                 </span>
//                             </div>
//                         `;
//                     });
//                 } else {
//                     purchaseContainer.innerHTML = `
//                         <div class="text-center py-6 border border-dashed border-gray-300 dark:border-gray-700 rounded-xl bg-gray-50/50 dark:bg-slate-900/50 mt-2">
//                             <i class="fas fa-box-open text-2xl text-gray-300 dark:text-gray-600 mb-2"></i>
//                             <p class="text-sm text-gray-500 font-medium">No premium templates purchased yet.</p>
//                         </div>`;
//                 }
//             }

//         } else {
//             alert("Error: " + data.message);
//             closeUserDetailView();
//         }
//     } catch(error) {
//         console.error("Error fetching user details:", error);
//         alert("Failed to load user details.");
//     }
// }

async function openUserDetail(userId) {
    try {
        const res = await fetch(`/api/admin/user-details/${userId}`);
        const data = await res.json();
        
        if (!data.success) {
            alert(data.message || "Failed to load user info");
            return;
        }

        const user = data.user;

        // 1. Header & Stats
        document.getElementById('detailUserName').innerText = user.full_name;
        document.getElementById('detailUserEmail').innerText = user.email;
        document.getElementById('detailResumeCount').innerText = user.resume_count;
        const dlCountEl = document.getElementById('detailDownloadCount');
        if (dlCountEl) dlCountEl.innerText = user.download_count ?? 0;
        document.getElementById('detailPlanBadge').innerText = user.plan_type;
        document.getElementById('detailCreditsBadge').innerText = user.ai_credits;
        
        // Status Badge
        const statusEl = document.getElementById('detailUserStatus');
        if (statusEl) {
            statusEl.innerText = user.status;
            statusEl.className = user.status === 'Active' 
                ? 'px-2.5 py-1 rounded-md text-xs font-medium bg-green-50 text-green-700 border border-green-200'
                : 'px-2.5 py-1 rounded-md text-xs font-medium bg-red-50 text-red-700 border border-red-200';
        }

        // 2. Activity Dates Fix
        document.getElementById('detailJoinedAt').innerText = user.joined_at;
        document.getElementById('detailLastActive').innerText = user.last_active;

        // Resource Manager inputs
        if (document.getElementById('manageUserId')) document.getElementById('manageUserId').value = user.id;
        if (document.getElementById('managePlan')) document.getElementById('managePlan').value = user.plan_type;
        if (document.getElementById('manageCredits')) document.getElementById('manageCredits').value = user.ai_credits;

        // 3. Render Saved Documents
        const docsContainer = document.getElementById('detailUserDocs');
        if (docsContainer) {
            if (user.saved_docs && user.saved_docs.length > 0) {
                docsContainer.innerHTML = user.saved_docs.map(doc => `
                    <div class="flex items-center justify-between p-3.5 bg-[#FAF9F6] rounded-xl border border-black/[0.08]">
                        <div>
                            <h5 class="text-sm font-medium text-neutral-900">${adminEscape(doc.title)}</h5>
                            <p class="text-xs text-neutral-500 mt-0.5 font-mono">${adminEscape(doc.template_name)} &middot; ${doc.updated_at}</p>
                        </div>
                        <span class="px-2.5 py-1 rounded-lg bg-white text-neutral-600 border border-black/[0.08] font-mono text-xs">Draft #${doc.id}</span>
                    </div>
                `).join('');
            } else {
                docsContainer.innerHTML = `<p class="text-xs text-neutral-500 py-2">No saved drafts</p>`;
            }
        }

        // 4. Render Downloaded PDF Copies (Cloudinary)
        const pdfContainer = document.getElementById('detailDownloadedPdfs');
        if (pdfContainer) {
            if (user.downloaded_pdfs && user.downloaded_pdfs.length > 0) {
                pdfContainer.innerHTML = user.downloaded_pdfs.map(pdf => `
                    <div class="flex items-center justify-between p-3.5 bg-[#FAF9F6] rounded-xl border border-black/[0.08]">
                        <div>
                            <h5 class="text-sm font-medium text-neutral-900 flex items-center gap-2">
                                <i class="fas fa-file-pdf text-neutral-500 text-xs"></i> ${adminEscape(pdf.resume_title)}
                            </h5>
                            <p class="text-xs text-neutral-500 mt-0.5 font-mono">${adminEscape(pdf.template_name)} &middot; ${pdf.downloaded_at}</p>
                        </div>
                        <a href="${pdf.pdf_url}" target="_blank" class="px-3 py-1.5 rounded-lg bg-white hover:bg-[#F4F3EF] text-neutral-900 border border-black/[0.14] font-medium text-xs flex items-center gap-1.5">
                            <i class="fas fa-external-link-alt text-xs text-neutral-500"></i> View PDF
                        </a>
                    </div>
                `).join('');
            } else {
                pdfContainer.innerHTML = `
                    <div class="text-center py-6 text-neutral-500 text-xs">
                        No downloaded PDF copies recorded
                    </div>
                `;
            }
        }

        // 5. Render Purchased Templates
        const purchasesContainer = document.getElementById('detailUserPurchases');
        if (purchasesContainer) {
            if (user.purchases && user.purchases.length > 0) {
                purchasesContainer.innerHTML = user.purchases.map(p => `
                    <div class="flex items-center justify-between p-3 bg-[#FAF9F6] rounded-lg border border-black/[0.08]">
                        <span class="text-sm font-medium text-neutral-900">${adminEscape(p.template_name)}</span>
                        <span class="text-xs text-neutral-500 font-mono tabular-nums">${p.purchase_date}</span>
                    </div>
                `).join('');
            } else {
                purchasesContainer.innerHTML = `<p class="text-xs text-neutral-500 py-2">No purchased templates</p>`;
            }
        }

        // Switch View
        document.getElementById('users-section').classList.add('hidden');
        document.getElementById('user-detail-view').classList.remove('hidden');
        // Switch View
        document.getElementById('users-section').classList.add('hidden');
        document.getElementById('user-detail-view').classList.remove('hidden');

        // 🟢 YAHAN CALL KARO CALENDAR KO:
        renderActivityCalendar(user.active_dates || []);

    } catch (err) {
        console.error("User Detail Error:", err);
        alert("Failed to load user profile.");
    }


}

function closeUserDetailView() {
    document.getElementById('user-detail-view').classList.add('hidden');
    document.getElementById('users-section').classList.remove('hidden');
}

function adjustCredits(amount) {
    const input = document.getElementById('manageCredits');
    let val = parseInt(input.value) || 0;
    val += amount;
    if(val < 0) val = 0;
    input.value = val;
}

async function saveUserResources(e) {
    e.preventDefault();
    
    const userId = document.getElementById('manageUserId').value;
    const plan = document.getElementById('managePlan').value;
    const credits = document.getElementById('manageCredits').value;

    if(!confirm(`Update User?\nPlan: ${plan}\nCredits: ${credits}`)) return;

    try {
        const res = await fetch('/api/admin/update-user-resources', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                user_id: userId,
                plan_type: plan,
                ai_credits: credits
            })
        });

        const data = await res.json();
        if(data.success) {
            alert("User Resources Updated!");
            document.getElementById('detailPlanBadge').innerText = plan;
            document.getElementById('detailCreditsBadge').innerText = credits;
        } else {
            alert("Error: " + data.message);
        }
    } catch(error) {
        console.error(error);
        alert("Update failed.");
    }
}

// ==========================================
// 🎨 TEMPLATE MANAGEMENT
// ==========================================
function openAddTemplateModal() {
    if (typeof syncAdminPhotoUploader === 'function') syncAdminPhotoUploader('newTempImageUrl', '');
    document.getElementById('addTemplateModal').classList.remove('hidden');
}

async function handleAddTemplate(e) {
    e.preventDefault();
    if (typeof isAdminPhotoUploading === 'function' && isAdminPhotoUploading()) {
        alert("Photo upload is still finishing. Please wait a second.");
        return;
    }
    
    const btn = document.getElementById('submitBtn');
    const originalText = btn.innerText;
    btn.innerText = "Processing...";
    btn.disabled = true;

    try {
        const formData = new FormData();
        
        formData.append('name', document.getElementById('newTempId').value.trim());
        formData.append('display_name', document.getElementById('newTempName').value.trim());
        formData.append('category', document.getElementById('newTempCat').value);
        formData.append('description', document.getElementById('newTempDesc').value.trim());
        formData.append('position', document.getElementById('newTempPosition').value);
        formData.append('badge', document.getElementById('newTempBadge').value);
        formData.append('is_premium', document.getElementById('newTempPremium').checked);
        const newPriceEl = document.getElementById('newTempPrice');
        formData.append('price', newPriceEl ? (newPriceEl.value || '0') : '0');
        const newPriceUsdEl = document.getElementById('newTempPriceUsd');
        formData.append('price_usd', newPriceUsdEl ? (newPriceUsdEl.value || '0') : '0');
        const jsonSpecEl = document.getElementById('newTempJsonSpec');
        const jsonSpecVal = jsonSpecEl ? jsonSpecEl.value.trim() : '';
        if (jsonSpecVal) {
            try { JSON.parse(jsonSpecVal); } catch (_) {
                alert("Invalid JSON Spec syntax. Leave blank to auto-clone default, or enter valid JSON.");
                return;
            }
            formData.append('json_spec', jsonSpecVal);
        }
        
        // 🟢 FIX: .files hatakar direct URL value uthayega
        const imgUrlInput = document.getElementById('newTempImageUrl');
        if (imgUrlInput && imgUrlInput.value.trim() !== '') {
            formData.append('image_url', imgUrlInput.value.trim());
        }

        const res = await fetch('/api/admin/add-template', {
            method: 'POST',
            body: formData
        });

        const data = await res.json();

        if (data.success) {
            alert("Template Published Successfully!");
            location.reload();
        } else {
            alert("Error: " + data.message);
        }
    } catch (error) {
        console.error("Template Submit Error:", error);
        alert("Something went wrong while adding the template!");
    } finally {
        btn.innerText = originalText;
        btn.disabled = false;
    }
}

async function openEditTemplateModal(id) {
    document.getElementById('editTempDbId').value = id;
    document.getElementById('editTempSystemId').textContent = 'Loading...';
    document.getElementById('editTempJsonSpec').value = '';
    document.getElementById('editTemplateModal').classList.remove('hidden');

    try {
        const res = await fetch(`/api/admin/template/${id}`);
        const data = await res.json();
        if (!data.success || !data.template) {
            alert("Failed to load template details");
            return;
        }
        const t = data.template;
        document.getElementById('editTempSystemId').textContent = t.name || '-';
        document.getElementById('editTempName').value = t.display_name || '';
        document.getElementById('editTempCat').value = (t.category || 'professional').toLowerCase();
        document.getElementById('editTempImageUrl').value = t.image_file || '';
        if (typeof syncAdminPhotoUploader === 'function') {
            syncAdminPhotoUploader('editTempImageUrl', t.image_file || '');
        }
        document.getElementById('editTempPrice').value = Number(t.price || 0);
        const editUsdEl = document.getElementById('editTempPriceUsd');
        if (editUsdEl) editUsdEl.value = Number(t.price_usd || 0);
        document.getElementById('editTempDesc').value = t.description || '';
        document.getElementById('editTempPremium').checked = Boolean(t.is_premium);
        const badgeVal = t.badge || '';
        document.getElementById('editTempBadge').value = badgeVal;
        const badgeSel = document.getElementById('editTempBadgeSelect');
        if (badgeSel) {
            const known = ['', 'ATS Friendly', 'New', 'Popular', 'Premium'];
            badgeSel.value = known.includes(badgeVal) ? badgeVal : '__custom__';
        }
        document.getElementById('editTempJsonSpec').value = data.json_spec || '';
    } catch (err) {
        console.error('Load template error:', err);
        alert('Error loading template details');
    }
}

async function handleEditTemplate(e) {
    e.preventDefault();
    if (typeof isAdminPhotoUploading === 'function' && isAdminPhotoUploading()) {
        alert("Photo upload is still finishing. Please wait a second.");
        return;
    }
    const jsonSpecVal = (document.getElementById('editTempJsonSpec').value || '').trim();
    if (jsonSpecVal) {
        try { JSON.parse(jsonSpecVal); } catch (_) {
            alert("Invalid JSON Spec syntax. Please fix JSON formatting before saving.");
            return;
        }
    }

    const btn = document.getElementById('editTempSubmitBtn');
    const oldText = btn ? btn.innerText : 'Update';
    if (btn) { btn.disabled = true; btn.innerText = 'Saving...'; }

    try {
        const data = {
            id: document.getElementById('editTempDbId').value,
            display_name: document.getElementById('editTempName').value.trim(),
            category: document.getElementById('editTempCat').value,
            image_url: document.getElementById('editTempImageUrl').value.trim(),
            price: Number(document.getElementById('editTempPrice').value || 0),
            price_usd: Number(document.getElementById('editTempPriceUsd')?.value || 0),
            description: document.getElementById('editTempDesc').value.trim(),
            is_premium: document.getElementById('editTempPremium').checked,
            badge: document.getElementById('editTempBadge').value.trim(),
            json_spec: jsonSpecVal
        };

        const res = await fetch('/api/admin/update-template', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });

        const result = await res.json();
        if (result.success) {
            alert("Template updated successfully!");
            location.reload();
        } else {
            alert("Update Failed: " + (result.message || 'Unknown error'));
        }
    } catch (err) {
        console.error('Update template error:', err);
        alert("Update Failed");
    } finally {
        if (btn) { btn.disabled = false; btn.innerText = oldText; }
    }
}

async function deleteTemplate(id) {
    if(!confirm("Delete this template permanently?")) return;
    
    const res = await fetch(`/api/admin/delete-template/${id}`, { method: 'DELETE' });
    const result = await res.json();
    
    if (result.success) {
        location.reload();
    } else {
        alert("Delete Failed");
    }
}

// ==========================================
// 📝 BLOG MANAGEMENT
// ==========================================
const BLOG_SITE = window.location.origin;
let blogSlugTouched = false;

function blogSlugify(text) {
    return String(text || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
        .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 80).replace(/-+$/g, '');
}

function closeBlogModal() {
    document.getElementById('addBlogModal').classList.add('hidden');
}

function openAddBlogModal() {
    const form = document.getElementById('addBlogForm');
    form.reset();
    form.elements.post_id.value = '';
    blogSlugTouched = false;
    document.getElementById('blogModalTitle').textContent = 'Write New Article';
    document.getElementById('blogSubmitBtn').textContent = 'Publish Post';
    if (typeof syncAdminPhotoUploader === 'function') syncAdminPhotoUploader('blogImage', '');
    document.getElementById('addBlogModal').classList.remove('hidden');
    refreshBlogSeoPreview();
}

async function openEditBlogModal(id) {
    try {
        const res = await fetch(`/api/admin/blog/${id}`);
        const data = await res.json();
        if (!res.ok || !data.success) { alert('Could not load this post: ' + (data.message || res.status)); return; }
        const p = data.post, form = document.getElementById('addBlogForm');
        form.reset();
        form.elements.post_id.value = p.id;
        form.elements.title.value = p.title || '';
        form.elements.slug.value = p.slug || '';
        form.elements.category.value = p.category || '';
        form.elements.summary.value = p.summary || '';
        form.elements.content.value = p.content || '';
        form.elements.image_url.value = (p.image_file && p.image_file.startsWith('http')) ? p.image_file : '';
        if (typeof syncAdminPhotoUploader === 'function') {
            syncAdminPhotoUploader('blogImage', p.image_file || '');
        }
        form.elements.meta_title.value = p.meta_title || '';
        form.elements.meta_description.value = p.meta_description || '';
        form.elements.status.value = p.status || 'published';
        blogSlugTouched = !!p.slug;           // an existing slug is never rewritten while the title is edited
        document.getElementById('blogModalTitle').textContent = 'Edit Article';
        document.getElementById('blogSubmitBtn').textContent = 'Save Changes';
        document.getElementById('addBlogModal').classList.remove('hidden');
        refreshBlogSeoPreview();
    } catch (err) {
        console.error(err);
        alert('Could not load this post.');
    }
}

function blogFormInput(el) {
    const form = document.getElementById('addBlogForm');
    if (el.name === 'slug') blogSlugTouched = true;
    if (el.name === 'title' && !blogSlugTouched) form.elements.slug.value = blogSlugify(el.value);
    refreshBlogSeoPreview();
}

function refreshBlogSeoPreview() {
    const f = document.getElementById('addBlogForm').elements;
    const title = (f.meta_title.value || f.title.value || 'Your article title').trim();
    const desc = (f.meta_description.value || f.summary.value || 'Your short summary appears here.').trim();
    const slug = (f.slug.value || blogSlugify(f.title.value) || 'your-article').trim();
    document.getElementById('seoPreviewUrl').textContent = `${BLOG_SITE.replace(/^https?:\/\//, '')} › blog › ${slug}`;
    document.getElementById('seoPreviewTitle').textContent = title.length > 60 ? title.slice(0, 57) + '...' : title;
    document.getElementById('seoPreviewDesc').textContent = desc.length > 160 ? desc.slice(0, 157) + '...' : desc;
    const mark = (id, len, max) => {
        const el = document.getElementById(id);
        el.textContent = `${len}/${max}`;
        el.className = 'text-xs font-normal ' + (len > max ? 'text-red-600' : 'text-gray-500');
    };
    mark('blogMetaTitleCount', f.meta_title.value.length, 60);
    mark('blogMetaDescCount', f.meta_description.value.length, 160);
    const words = f.content.value.replace(/<[^>]*>/g, ' ').trim().split(/\s+/).filter(Boolean).length;
    document.getElementById('blogWordCount').textContent = words ? `${words} words, about ${Math.max(1, Math.round(words / 200))} min read` : '';
}

async function handleAddBlog(event) {
    event.preventDefault();
    if (typeof isAdminPhotoUploading === 'function' && isAdminPhotoUploading()) {
        alert("Cover photo upload is still finishing. Please wait a second.");
        return;
    }
    const form = event.target;
    const id = form.elements.post_id.value;
    const btn = document.getElementById('blogSubmitBtn');
    const label = btn.textContent;
    btn.disabled = true; btn.textContent = 'Saving...';
    try {
        const response = await fetch(id ? `/api/admin/blog/update/${id}` : '/api/admin/blog/add', { method: 'POST', body: new FormData(form) });
        let result = {};
        try { result = await response.json(); } catch (_) { /* not JSON */ }
        if (response.ok && result.success) {
            alert('' + (result.message || 'Saved'));
            closeBlogModal();
            window.location.reload();
        } else {
            alert('Failed: ' + (result.message || ('Server error ' + response.status)));
        }
    } catch (error) {
        console.error('Blog Error:', error);
        alert('Failed to save the article. Please check the console.');
    } finally {
        btn.disabled = false; btn.textContent = label;
    }
}

async function deleteBlog(id) {
    if (!confirm("Are you sure you want to delete this post?")) return;

    try {
        const response = await fetch(`/api/admin/delete-blog/${id}`, {
            method: 'DELETE'
        });
        const result = await response.json();

        if (result.success) {
            location.reload();
        } else {
            alert("Failed to delete post");
        }
    } catch (error) {
        console.error(error);
        alert("Error deleting post");
    }
}

// ==========================================
// 🖼️ GALLERY MANAGER
// ==========================================
function updateGalleryCounts() {
    const all = allGalleryImages.length;
    const garbage = allGalleryImages.filter(img => img.status === 'garbage').length;
    const used = all - garbage;
    const elAll = document.getElementById('galCountAll');
    const elGarb = document.getElementById('galCountGarbage');
    const elUsed = document.getElementById('galCountUsed');
    const delAllBtn = document.getElementById('deleteAllGarbageBtn');
    if (elAll) elAll.textContent = all;
    if (elGarb) elGarb.textContent = garbage;
    if (elUsed) elUsed.textContent = used;
    if (delAllBtn) delAllBtn.classList.toggle('hidden', garbage === 0);
}

async function loadGalleryImages() {
    const grid = document.getElementById('galleryGrid');
    grid.innerHTML = '<div class="col-span-full text-center py-10"><i class="fas fa-spinner fa-spin text-3xl text-blue-500"></i><p class="mt-2 text-gray-500">Scanning storage...</p></div>';

    try {
        const response = await fetch('/api/admin/gallery-scan');
        allGalleryImages = await response.json();
        updateGalleryCounts();
        renderGallery(allGalleryImages);
    } catch (error) {
        console.error("Gallery Error:", error);
        grid.innerHTML = '<p class="col-span-full text-center text-red-500">Failed to load gallery.</p>';
    }
}

function renderGallery(images) {
    const grid = document.getElementById('galleryGrid');
    grid.innerHTML = '';

    if (!Array.isArray(images) || images.length === 0) {
        grid.innerHTML = '<div class="col-span-full text-center py-10 text-neutral-500 text-sm">No images found</div>';
        return;
    }

    const folderLabels = { 'blog': 'Blog', 'template-previews': 'Template', 'images': 'Site Asset' };

    images.forEach(img => {
        const isUsed = img.status === 'used';
        const statusColor = isUsed ? 'bg-[#0F766E]' : 'bg-red-700';
        const statusText = isUsed ? 'In use' : 'Unused';
        const borderClass = isUsed ? 'border-black/[0.08]' : 'border-red-300';
        const folder = img.folder || 'blog';
        const folderTag = folderLabels[folder] || folder;

        grid.innerHTML += `
            <div class="relative bg-white rounded-xl border ${borderClass} overflow-hidden">
                <div class="absolute top-2 left-2 px-2 py-0.5 text-xs font-medium text-white rounded ${statusColor} z-10">
                    ${statusText}
                </div>
                <div class="absolute top-2 right-2 px-2 py-0.5 text-xs font-mono bg-white/90 text-neutral-800 border border-black/[0.08] rounded z-10">
                    ${adminEscape(folderTag)}
                </div>
                <div class="h-32 bg-[#F4F3EF] overflow-hidden relative border-b border-black/[0.06]">
                    <img src="${img.url}" class="w-full h-full object-cover" loading="lazy">
                </div>
                <div class="p-3">
                    <p class="text-xs text-neutral-700 truncate font-mono" title="${adminEscape(img.name)}">${adminEscape(img.name)}</p>
                    <p class="text-xs text-neutral-500 mt-1 font-mono tabular-nums">${img.size} KB</p>
                    ${!isUsed ? `
                        <button onclick="deleteImage('${adminEscape(img.name)}', '${adminEscape(folder)}')" class="mt-2 w-full py-1.5 bg-white text-red-700 hover:bg-red-50 text-xs font-medium rounded-lg border border-red-200">
                            <i class="fas fa-trash mr-1"></i> Delete
                        </button>
                    ` : `
                        <div class="mt-2 w-full py-1.5 text-center text-xs text-emerald-800 bg-emerald-50 rounded-lg border border-emerald-200">
                            Referenced
                        </div>
                    `}
                </div>
            </div>
        `;
    });
}

function filterGallery(type) {
    if (type === 'all') {
        renderGallery(allGalleryImages);
    } else {
        const filtered = allGalleryImages.filter(img => img.status === type);
        renderGallery(filtered);
    }
}

async function deleteImage(filename, folder) {
    if(!confirm("Delete this unused image permanently? This cannot be undone.")) return;

    try {
        const res = await fetch('/api/admin/delete-image', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ filename: filename, folder: folder || 'blog' })
        });
        
        const data = await res.json();
        
        if (data.success) {
            allGalleryImages = allGalleryImages.filter(img => !(img.name === filename && (img.folder || 'blog') === (folder || 'blog')));
            updateGalleryCounts();
            renderGallery(allGalleryImages);
        } else {
            alert("Error: " + data.error);
        }
    } catch (e) {
        console.error(e);
        alert("Failed to delete image.");
    }
}

async function deleteAllGarbageImages() {
    const garbageList = allGalleryImages.filter(img => img.status === 'garbage');
    if (garbageList.length === 0) return;
    if (!confirm(`Delete ALL ${garbageList.length} unused (Garbage) images permanently? This cannot be undone.`)) return;

    for (const img of garbageList) {
        try {
            await fetch('/api/admin/delete-image', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ filename: img.name, folder: img.folder || 'blog' })
            });
        } catch (e) {
            console.error('Bulk delete failed for', img.name, e);
        }
    }
    await loadGalleryImages();
}

// ==========================================
// ⚙️ SETTINGS MANAGER
// ==========================================
function updateMaintenanceIndicators(isOn) {
    const liveBadge = document.getElementById('maintenanceLiveBadge');
    const topBadge = document.getElementById('maintenanceTopBadge');
    if (liveBadge) {
        if (isOn) {
            liveBadge.className = 'inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-xs font-medium bg-red-50 text-red-700 border border-red-200';
            liveBadge.textContent = 'Maintenance active';
        } else {
            liveBadge.className = 'inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-xs font-medium bg-emerald-50 text-emerald-800 border border-emerald-200';
            liveBadge.textContent = 'Site online';
        }
    }
    if (topBadge) {
        if (isOn) {
            topBadge.classList.remove('hidden');
            topBadge.classList.add('inline-flex');
        } else {
            topBadge.classList.add('hidden');
            topBadge.classList.remove('inline-flex');
        }
    }
}

function initRealtimeMaintenanceToggle() {
    const toggle = document.getElementById('maintenance_mode');
    if (!toggle || toggle.dataset.bound === '1') return;
    toggle.dataset.bound = '1';

    toggle.addEventListener('change', async () => {
        const nextVal = Boolean(toggle.checked);
        toggle.disabled = true;
        try {
            const res = await fetch('/api/admin/update-settings', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ maintenance_mode: nextVal ? 'true' : 'false' })
            });
            const result = await res.json();
            if (!res.ok || !result.success) {
                throw new Error(result.error || result.message || 'Failed to update Maintenance Mode');
            }
            updateMaintenanceIndicators(nextVal);
        } catch (err) {
            toggle.checked = !nextVal;
            updateMaintenanceIndicators(!nextVal);
            alert('Error toggling Maintenance Mode: ' + err.message);
        } finally {
            toggle.disabled = false;
        }
    });
}

async function loadSettings() {
    try {
        const res = await fetch('/api/admin/settings');
        const settings = await res.json();
        
        document.getElementById('site_title').value = settings.site_title || '';
        document.getElementById('gemini_api_key').value = settings.gemini_api_key || '';
        document.getElementById('ai_model').value = settings.ai_model || 'gemini-1.5-flash';
        document.getElementById('free_resume_limit').value = settings.free_resume_limit || 1;
        document.getElementById('enable_signups').checked = (settings.enable_signups === 'true');
        const isMaint = (settings.maintenance_mode === 'true');
        document.getElementById('maintenance_mode').checked = isMaint;
        updateMaintenanceIndicators(isMaint);
        document.getElementById('stripe_public_key').value = settings.stripe_public_key || '';
        document.getElementById('stripe_secret_key').value = settings.stripe_secret_key || '';
        document.getElementById('google_client_id').value = settings.google_client_id || '';
        document.getElementById('linkedin_client_id').value = settings.linkedin_client_id || '';
        document.getElementById('google_analytics_id').value = settings.google_analytics_id || '';
        ['usd_plan_monthly','usd_plan_yearly','usd_plan_lifetime','usd_pack_ai_25','usd_pack_ai_100','usd_pack_dl_resume_10','usd_pack_dl_cover_10'].forEach((k) => {
            const el = document.getElementById(k);
            if (el && settings[k] !== undefined) el.value = settings[k];
        });

    } catch (error) {
        console.error("Error loading settings:", error);        
    }
}

async function saveSettings() {
    const btn = document.querySelector('#settings-section button[type="button"][onclick*="saveSettings"]') || document.querySelector('#settings-section button');
    const originalText = btn.innerHTML;
    btn.innerHTML = '<i class="fas fa-spinner fa-spin mr-2"></i> Saving...';
    btn.disabled = true;

    const isMaint = document.getElementById('maintenance_mode').checked;
    const data = {
        site_title: document.getElementById('site_title').value,
        gemini_api_key: document.getElementById('gemini_api_key').value,
        ai_model: document.getElementById('ai_model').value,
        free_resume_limit: document.getElementById('free_resume_limit').value,
        enable_signups: document.getElementById('enable_signups').checked ? 'true' : 'false',
        maintenance_mode: isMaint ? 'true' : 'false',
        stripe_public_key: document.getElementById('stripe_public_key').value,
        stripe_secret_key: document.getElementById('stripe_secret_key').value,
        google_client_id: document.getElementById('google_client_id').value,
        linkedin_client_id: document.getElementById('linkedin_client_id').value,
        google_analytics_id: document.getElementById('google_analytics_id').value
    };
    ['usd_plan_monthly','usd_plan_yearly','usd_plan_lifetime','usd_pack_ai_25','usd_pack_ai_100','usd_pack_dl_resume_10','usd_pack_dl_cover_10'].forEach((k) => {
        const el = document.getElementById(k);
        if (el && el.value !== '') data[k] = el.value;
    });

    try {
        const res = await fetch('/api/admin/update-settings', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(data)
        });
        
        const result = await res.json();
        if(result.success) {
            updateMaintenanceIndicators(isMaint);
            alert("Settings Updated Successfully!");
        } else {
            alert("Error: " + result.error);
        }
    } catch (error) {
        console.error(error);
        alert("Failed to save settings.");
    } finally {
        btn.innerHTML = originalText;
        btn.disabled = false;
    }
}

// ==========================================
// 🔐 SECURITY & ADMIN MANAGEMENT
// ==========================================

// Change Password
async function changePassword() {
    const newPass = document.getElementById('new_admin_password').value;
    const btn = document.getElementById('changePassBtn');
    
    if(!newPass || newPass.length < 6) {
        alert("Password must be at least 6 characters long.");
        return;
    }
    
    if(!confirm("Are you sure you want to change your password?")) return;

    const originalText = btn.innerText;
    btn.innerText = "Updating...";
    btn.disabled = true;

    try {
        const res = await fetch('/api/admin/change-password', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ new_password: newPass })
        });
        
        const data = await res.json();
        if(data.success) {
            alert("Password Updated! Please login again.");
            location.reload();
        } else {
            alert("Error: " + data.message);
        }
    } catch(e) {
        alert("Failed to update password.");
    } finally {
        btn.innerText = originalText;
        btn.disabled = false;
    }
}

// Add Admin
function openAddAdminModal() {
    document.getElementById('addAdminModal').classList.remove('hidden');
}

async function handleAddAdmin(e) {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = Object.fromEntries(formData.entries());

    try {
        const res = await fetch('/api/admin/add-admin', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(data)
        });
        
        const result = await res.json();
        
        if(result.success) {
            alert("New Admin Added Successfully!");
            location.reload();
        } else {
            alert("Error: " + result.message);
        }
    } catch(e) {
        console.error(e);
        alert("Failed to add admin");
    }
}

// Toggle Admin Status
async function toggleAdminStatus(id) {
    if(!confirm("Change admin status?")) return;
    const res = await fetch(`/api/admin/toggle-admin-status/${id}`, { method: 'POST' });
    if(res.ok) location.reload();
}

// Delete Admin
async function deleteAdmin(id) {
    if(!confirm("Permanently delete this Admin?")) return;

    try {
        const res = await fetch(`/api/admin/delete-admin/${id}`, { 
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' }
        });
        
        const data = await res.json();

        if (data.success) {
            alert("Admin Deleted!");
            location.reload();
        } else {
            alert("Error: " + data.message);
        }
    } catch (e) {
        console.error(e);
        alert("Failed to delete admin.");
    }
}

// ==========================================
// 📧 ADVANCED NEWSLETTER & TEST HANDLER
// ==========================================
async function triggerNewsletter(mode) {
    const subject = document.getElementById('nlSubject').value.trim();
    const message = document.getElementById('nlMessage').value.trim();
    const bannerImage = document.getElementById('nlBannerImage').value.trim();
    const btnText = document.getElementById('nlBtnText').value.trim();
    const btnUrl = document.getElementById('nlBtnUrl').value.trim();
    const footerNote = document.getElementById('nlFooterNote').value.trim();
    const testEmail = document.getElementById('testEmailInput').value.trim();

    if (!subject || !message) {
        alert("Please enter at least a Subject and Message body!");
        return;
    }

    if (mode === 'test') {
        if (!testEmail) {
            alert("Please enter an email address in the 'Test Single Email' box!");
            document.getElementById('testEmailInput').focus();
            return;
        }
    } else if (mode === 'blast') {
        if (!confirm("Confirm newsletter blast\n\nThis will send this newsletter email to ALL registered users in your database!")) {
            return;
        }
    }

    // Button loading animation
    const targetBtn = mode === 'test' ? document.getElementById('sendTestBtn') : document.getElementById('sendBlastBtn');
    const originalText = targetBtn.innerHTML;
    targetBtn.innerHTML = '<i class="fas fa-spinner fa-spin mr-2"></i> Sending...';
    targetBtn.disabled = true;

    try {
        const response = await fetch('/api/admin/send-newsletter', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                send_type: mode,
                test_email: testEmail,
                subject: subject,
                message: message,
                banner_image: bannerImage,
                action_btn_text: btnText,
                action_btn_url: btnUrl,
                footer_note: footerNote
            })
        });

        const data = await response.json();

        if (data.success) {
            alert(data.message);
            if (mode === 'blast') {
                document.getElementById('newsletterMainForm').reset();
            }
        } else {
            alert("Error: " + data.message);
        }
    } catch (error) {
        console.error("Newsletter error:", error);
        alert("Failed to send. Please check your network and Brevo API key.");
    } finally {
        targetBtn.innerHTML = originalText;
        targetBtn.disabled = false;
    }
}

async function triggerManualMonthlyBackup() {
    const btn = document.getElementById('btnMonthlyBackup');
    const originalText = btn ? btn.innerHTML : '';

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="fas fa-spinner fa-spin mr-2"></i> Packing & Sending...';
    }

    try {
        const res = await fetch('/api/admin/trigger-monthly-backup', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });
        const data = await res.json();

        if (data.success) {
            alert("" + data.message);
        } else {
            alert("" + (data.message || "Failed to trigger backup"));
        }
    } catch (err) {
        console.error("Backup Trigger Error:", err);
        alert("Server error while triggering backup.");
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = originalText;
        }
    }
}

function renderActivityCalendar(activeDates = []) {
    const calendarEl = document.getElementById('userActivityCalendar');
    if (!calendarEl) return;
    calendarEl.innerHTML = '';

    const today = new Date();
    const year = today.getFullYear();
    const month = today.getMonth(); // 0-indexed: Sept = 8

    const firstDayIndex = new Date(year, month, 1).getDay();
    const totalDays = new Date(year, month + 1, 0).getDate();

    // Clean dates array to match strings reliably
    const cleanActiveDates = activeDates.map(d => String(d).trim());

    // Empty cells before 1st day of month
    for (let i = 0; i < firstDayIndex; i++) {
        calendarEl.innerHTML += `<div class="h-9 rounded-lg bg-[#FAF9F6] opacity-50"></div>`;
    }

    // Days 1 to 30/31
    for (let day = 1; day <= totalDays; day++) {
        const formattedMonth = String(month + 1).padStart(2, '0');
        const formattedDay = String(day).padStart(2, '0');
        const dateStr = `${year}-${formattedMonth}-${formattedDay}`;

        const isActive = cleanActiveDates.includes(dateStr);

        let boxStyle = isActive 
            ? "bg-[#0F766E] text-white font-medium border border-[#115E59]" 
            : "bg-[#FAF9F6] text-neutral-600 border border-black/[0.06] hover:bg-[#F4F3EF]";

        calendarEl.innerHTML += `
            <div class="h-9 flex items-center justify-center rounded-lg text-xs font-mono tabular-nums cursor-default select-none ${boxStyle}" title="${dateStr}${isActive ? ' (Active)' : ''}">
                ${day}
            </div>
        `;
    }
}

// switchTab function ke andar add karein:
// else if (targetHref === '#reviews') { loadAdminReviews(); }
// Reviews ko memory me store rakhne ke liye variable
let loadedReviewsRegistry = {};

let currentReviewToDelete = null;

async function loadAdminReviews() {
    const tbody = document.getElementById('adminReviewsTableBody');
    if (!tbody) return;
    tbody.innerHTML = '<tr><td colspan="6" class="text-center py-8 text-gray-400"><i class="fas fa-spinner fa-spin mr-2"></i>Loading reviews...</td></tr>';

    try {
        const res = await fetch('/api/admin/reviews/all');
        const data = await res.json();

        if (!data.success || !data.reviews || !data.reviews.length) {
            tbody.innerHTML = '<tr><td colspan="6" class="text-center py-8 text-gray-400">No user reviews submitted yet.</td></tr>';
            return;
        }

        tbody.innerHTML = data.reviews.map(r => {
            const safeRating = Math.min(5, Math.max(0, parseInt(r.rating) || 0));
            const stars = '★'.repeat(safeRating) + '☆'.repeat(5 - safeRating);
            const isApproved = r.is_approved === 1 || r.is_approved === true;

            return `
                <tr class="hover:bg-[#FAF9F6]">
                    <td class="px-6 py-3.5 whitespace-nowrap">
                        <div class="font-medium text-neutral-900">${adminEscape(r.user_name || 'Anonymous')}</div>
                        <div class="text-xs text-neutral-500">${adminEscape(r.email || 'N/A')}</div>
                    </td>
                    <td class="px-6 py-3.5 whitespace-nowrap">
                        <span class="text-amber-600 font-medium text-sm tabular-nums">${stars}</span>
                    </td>
                    <td class="px-6 py-3.5 max-w-md">
                        <p class="text-neutral-700 text-sm line-clamp-2">${adminEscape(r.comment || '')}</p>
                    </td>
                    <td class="px-6 py-3.5 whitespace-nowrap text-xs text-neutral-500 font-mono tabular-nums">
                        ${r.formatted_date || 'Recently'}
                    </td>
                    <td class="px-6 py-3.5 whitespace-nowrap">
                        <button onclick="toggleReviewApproval(${r.id}, ${!isApproved})" class="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium rounded-md border ${isApproved ? 'bg-green-50 text-green-700 border-green-200 hover:bg-green-100' : 'bg-amber-50 text-amber-800 border-amber-200 hover:bg-amber-100'}">
                            <span class="w-1.5 h-1.5 rounded-full ${isApproved ? 'bg-green-600' : 'bg-amber-600'}"></span>
                            ${isApproved ? 'Visible' : 'Hidden'}
                        </button>
                    </td>
                    <td class="px-6 py-3.5 whitespace-nowrap text-right">
                        <button onclick="openDeleteReviewModal(this, ${r.id})" 
                                data-comment="${adminEscape(r.comment || '')}" 
                                class="px-2.5 py-1.5 rounded-lg bg-white text-red-700 border border-black/[0.12] hover:bg-red-50 text-xs font-medium">
                            Delete
                        </button>
                    </td>
                </tr>
            `;
        }).join('');

    } catch (err) {
        console.error("Failed to load reviews:", err);
        tbody.innerHTML = '<tr><td colspan="6" class="text-center py-8 text-red-400">Failed to load reviews.</td></tr>';
    }
}

function openDeleteReviewModal(btnEl, reviewId) {
    currentReviewToDelete = reviewId;
    const commentText = btnEl.getAttribute('data-comment') || '';

    document.getElementById('targetReviewId').value = reviewId;
    document.getElementById('targetReviewPreview').innerText = `"${commentText}"`;
    document.getElementById('deleteReviewModal').classList.remove('hidden');
}

async function toggleReviewApproval(reviewId, newStatus) {
    try {
        const res = await fetch('/api/admin/reviews/toggle', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ review_id: reviewId, status: newStatus })
        });
        const data = await res.json();
        if (data.success) {
            loadAdminReviews();
        } else {
            alert("Failed to update review status.");
        }
    } catch (err) {
        console.error(err);
    }
}


function closeDeleteReviewModal() {
    document.getElementById('deleteReviewModal').classList.add('hidden');
    currentReviewToDelete = null;
}

async function confirmDeleteAbusiveReview() {
    if (!currentReviewToDelete) return;

    const btn = document.getElementById('confirmDeleteReviewBtn');
    const originalText = btn.innerText;
    btn.innerText = "Processing...";
    btn.disabled = true;

    const sendWarning = document.getElementById('sendWarningEmailCheckbox').checked;
    const reason = document.getElementById('warningReasonSelect').value;

    try {
        const res = await fetch(`/api/admin/reviews/delete/${currentReviewToDelete}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                send_warning: sendWarning,
                reason: reason
            })
        });

        const data = await res.json();
        if (data.success) {
            closeDeleteReviewModal();
            loadAdminReviews();
        } else {
            alert("Error: " + (data.message || "Failed to remove review"));
        }
    } catch (err) {
        console.error(err);
        alert("Server error while deleting review.");
    } finally {
        btn.innerText = originalText;
        btn.disabled = false;
    }
}

let _activePhotoUploads = 0;

function isAdminPhotoUploading() {
    return _activePhotoUploads > 0;
}

function _resolvePreviewSrc(folder, rawVal) {
    const val = String(rawVal || '').trim();
    if (!val) return '';
    if (val.startsWith('http://') || val.startsWith('https://') || val.startsWith('/')) return val;
    if (folder === 'templates') return `/static/images/template-previews/${val}`;
    if (folder === 'blog') return `/static/images/blog/${val}`;
    return '';
}

function syncAdminPhotoUploader(targetId, rawVal, noteText) {
    const wrap = document.querySelector(`[data-photo-uploader][data-target="${targetId}"]`);
    if (!wrap) return;
    const hidden = document.getElementById(targetId);
    const preview = wrap.querySelector('[data-photo-preview]');
    const clearBtn = wrap.querySelector('[data-photo-clear]');
    const status = wrap.querySelector('[data-photo-status]');
    const btnLabel = wrap.querySelector('[data-photo-btn-label]');
    const folder = wrap.dataset.folder || 'general';
    const val = String(rawVal || '').trim();
    const src = _resolvePreviewSrc(folder, val);

    if (hidden && hidden.value !== val) {
        hidden.value = val;
    }
    if (preview) {
        if (src) {
            preview.src = src;
            preview.classList.remove('hidden');
        } else {
            preview.removeAttribute('src');
            preview.classList.add('hidden');
        }
    }
    if (clearBtn) {
        clearBtn.classList.toggle('hidden', !val);
    }
    if (btnLabel) {
        btnLabel.textContent = val ? 'Change Photo' : 'Choose Photo';
    }
    if (status) {
        status.className = 'text-[11px] mt-1.5 leading-snug ' + (noteText ? 'text-emerald-700 font-medium' : 'text-neutral-500');
        status.textContent = noteText || (val ? 'Photo attached and ready.' : (wrap.dataset.defaultHelp || 'Any image format · auto-compressed to WebP on Cloudinary'));
    }
}

function initAdminPhotoUploaders() {
    document.querySelectorAll('[data-photo-uploader]').forEach(wrap => {
        const targetId = wrap.dataset.target;
        const folder = wrap.dataset.folder || 'general';
        const maxPx = parseInt(wrap.dataset.maxPx || '1200', 10);
        const targetKb = parseInt(wrap.dataset.targetKb || '160', 10);
        const hidden = document.getElementById(targetId);
        const fileInput = wrap.querySelector('[data-photo-file]');
        const clearBtn = wrap.querySelector('[data-photo-clear]');
        const status = wrap.querySelector('[data-photo-status]');
        const btnLabel = wrap.querySelector('[data-photo-btn-label]');

        if (status && !wrap.dataset.defaultHelp) {
            wrap.dataset.defaultHelp = status.textContent.trim();
        }

        if (clearBtn) {
            clearBtn.addEventListener('click', () => {
                if (fileInput) fileInput.value = '';
                if (hidden) hidden.value = '';
                syncAdminPhotoUploader(targetId, '');
            });
        }

        if (fileInput) {
            fileInput.addEventListener('change', async () => {
                const file = fileInput.files && fileInput.files[0];
                if (!file) return;

                const origBytes = file.size || 0;
                const fmtSize = window.ATSImageCompress
                    ? window.ATSImageCompress.formatSize
                    : (b => Math.max(1, Math.round((b || 0) / 1024)) + ' KB');

                _activePhotoUploads++;
                if (btnLabel) btnLabel.textContent = 'Uploading...';
                if (status) {
                    status.className = 'text-[11px] text-[#0F766E] font-medium mt-1.5 leading-snug';
                    status.textContent = `Compressing (${fmtSize(origBytes)}) to WebP...`;
                }

                try {
                    let readyFile = file;
                    if (window.ATSImageCompress && typeof window.ATSImageCompress.compressToWebp === 'function') {
                        readyFile = await window.ATSImageCompress.compressToWebp(file, { maxPx, targetKb });
                    }
                    if (status) {
                        status.textContent = `Uploading WebP (${fmtSize(readyFile.size || origBytes)}) to Cloudinary...`;
                    }

                    const fd = new FormData();
                    fd.append('file', readyFile, readyFile.name || 'photo.webp');
                    fd.append('folder', folder);

                    const res = await fetch('/api/admin/upload-image', { method: 'POST', body: fd });
                    const data = await res.json().catch(() => ({}));
                    if (!res.ok || !data.success || !data.url) {
                        throw new Error(data.message || `Upload failed (${res.status})`);
                    }

                    if (hidden) hidden.value = data.url;
                    const finalBytes = data.final_bytes || readyFile.size || origBytes;
                    syncAdminPhotoUploader(
                        targetId,
                        data.url,
                        `WebP ready: ${fmtSize(origBytes)} -> ${fmtSize(finalBytes)} · Uploaded to Cloudinary`
                    );
                } catch (err) {
                    console.error('Admin photo upload error:', err);
                    if (status) {
                        status.className = 'text-[11px] text-red-700 font-medium mt-1.5 leading-snug';
                        status.textContent = err.message || 'Upload failed. Please try another photo.';
                    }
                    if (btnLabel) btnLabel.textContent = (hidden && hidden.value) ? 'Change Photo' : 'Choose Photo';
                } finally {
                    _activePhotoUploads = Math.max(0, _activePhotoUploads - 1);
                    fileInput.value = '';
                }
            });
        }
    });
}

document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-progress-width]').forEach(el => {
        const val = Math.max(0, Math.min(100, parseFloat(el.dataset.progressWidth) || 0));
        el.style.width = `${val}%`;
    });
    initAdminPhotoUploaders();
});
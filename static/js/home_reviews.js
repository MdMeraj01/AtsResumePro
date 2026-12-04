// ---- XSS protection: always escape DB text before putting it in innerHTML ----
function escapeReviewHtml(v) {
    return String(v == null ? '' : v)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// static/js/home_reviews.js
document.addEventListener('DOMContentLoaded', async () => {
    const grid = document.getElementById('homeReviewsGrid');
    if (!grid) return;

    try {
        const res = await fetch('/api/reviews/recent');
        const data = await res.json();

        if (data.success && data.reviews && data.reviews.length > 0) {
            grid.innerHTML = data.reviews.map(rev => {
                const ratingCount = parseInt(rev.rating) || 5;
                
                let starHtml = '';
                for (let i = 1; i <= 5; i++) {
                    if (i <= ratingCount) {
                        starHtml += '<i class="fas fa-star text-amber-500 text-xs" aria-hidden="true"></i> ';
                    } else {
                        starHtml += '<i class="far fa-star text-slate-300 text-xs" aria-hidden="true"></i> ';
                    }
                }

                const rawName = String(rev.user_name || 'Verified User');
                const userName = escapeReviewHtml(rawName);
                const commentText = escapeReviewHtml(rev.comment || '');
                const reviewDate = escapeReviewHtml(rev.date || 'Recent');
                const photoRaw = String(rev.user_photo || '').trim();
                const userPhoto = /^(https?:\/\/|\/)/i.test(photoRaw)
                    ? escapeReviewHtml(photoRaw)
                    : `https://ui-avatars.com/api/?name=${encodeURIComponent(rawName)}&background=0f766e&color=fff&bold=true`;

                return `
                    <div class="relative group bg-white border border-slate-200 hover:border-emerald-400 p-6 rounded-3xl transition-all duration-300 hover:-translate-y-1 shadow-sm hover:shadow-lg flex flex-col justify-between overflow-hidden">
                        <div>
                            <!-- Header: Stars + Quote Icon -->
                            <div class="flex items-center justify-between mb-4">
                                <div class="flex items-center gap-1.5 bg-amber-50 px-3 py-1 rounded-full border border-amber-200">
                                    ${starHtml}
                                    <span class="text-xs font-bold text-amber-800 ml-1">${ratingCount}.0</span>
                                </div>
                                <i class="fas fa-quote-right text-emerald-200 group-hover:text-emerald-300 text-xl transition-colors duration-300" aria-hidden="true"></i>
                            </div>

                            <!-- Review Text -->
                            <p class="text-slate-700 text-sm leading-relaxed mb-6 font-normal">
                                "${commentText}"
                            </p>
                        </div>

                        <!-- User Profile Info Footer -->
                        <div class="flex items-center justify-between border-t border-slate-100 pt-4 mt-auto">
                            <div class="flex items-center gap-3">
                                <div class="relative">
                                    <img src="${userPhoto}" alt="${userName}" width="40" height="40" loading="lazy" class="w-10 h-10 rounded-full object-cover ring-2 ring-emerald-500/30 shadow-sm" onerror="this.src='https://ui-avatars.com/api/?name=${encodeURIComponent(userName)}&background=0f766e&color=fff'">
                                    <span class="absolute bottom-0 right-0 w-3 h-3 bg-emerald-500 border-2 border-white rounded-full"></span>
                                </div>
                                <div>
                                    <h4 aria-level="3" class="text-sm font-bold text-gray-900 leading-tight flex items-center gap-1.5">
                                        ${userName}
                                        <i class="fas fa-check-circle text-[11px] text-emerald-600" title="Verified Candidate" aria-hidden="true"></i>
                                    </h4>
                                    <span class="text-[11px] text-emerald-700 font-medium">Verified Job Seeker</span>
                                </div>
                            </div>

                            <span class="text-[11px] text-slate-500 font-medium">${reviewDate}</span>
                        </div>
                    </div>
                `;
            }).join('');
        } else {
            grid.innerHTML = `<p class="col-span-full text-center text-gray-400 py-6">No reviews yet. Be the first to leave one!</p>`;
        }
    } catch (e) {
        console.error("Home reviews fetch error:", e);
        grid.innerHTML = `<p class="col-span-full text-center text-gray-500 py-6">Unable to load reviews right now.</p>`;
    }
});
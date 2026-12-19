// Article archive: briefings published more than 364 days ago are listed on
// articles-archive.html instead of articles.html. Article URLs never change.
// scripts/archive-articles.py writes the same move into the HTML at each deploy;
// keep ARCHIVE_AFTER_DAYS the same in both files.

(() => {
    const ARCHIVE_AFTER_DAYS = 364;

    // Dates are YYYY-MM-DD, compared as whole UTC days.
    const isExpired = (published) => {
        const days = Math.floor(Date.now() / 86400000) - Date.parse(published) / 86400000;
        return days > ARCHIVE_AFTER_DAYS;
    };

    const expiredCards = (root) =>
        [...root.querySelectorAll('.article-card[data-published]')]
            .filter(card => isExpired(card.dataset.published));

    const currentGrid = document.querySelector('[data-articles="current"]');
    const archiveGrid = document.querySelector('[data-articles="archive"]');

    if (currentGrid) {
        expiredCards(currentGrid).forEach(card => card.remove());
    }

    // Pick up briefings that have expired since the last deploy.
    if (archiveGrid) {
        fetch('articles.html')
            .then(response => {
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                return response.text();
            })
            .then(html => {
                const page = new DOMParser().parseFromString(html, 'text/html');
                // Anything still on articles.html is newer than what is already archived.
                archiveGrid.prepend(...expiredCards(page));
            })
            .catch(() => {
                const note = document.querySelector('.archive-empty');
                if (note) note.textContent = 'The archive could not be fully loaded. Please refresh the page.';
            });
    }

    // Archived briefings carry a notice above the headline.
    const header = document.querySelector('.article-header');
    const schema = document.querySelector('script[type="application/ld+json"]');
    const published = schema && schema.textContent.match(/"datePublished":\s*"(\d{4}-\d{2}-\d{2})"/);

    if (header && published && isExpired(published[1])) {
        const date = new Date(published[1]).toLocaleDateString('en-US', {
            year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC'
        });
        const notice = document.createElement('p');
        notice.style.cssText = 'margin: 0 0 1.5rem; padding: 0.75rem 1rem; background: var(--light-grey); '
            + 'border-left: 4px solid var(--crimson); color: var(--text-dark); font-size: 1rem; line-height: 1.5;';
        notice.innerHTML = `<strong>From the archive.</strong> Published ${date}. `
            + '<a href="articles.html" style="color: var(--navy); text-decoration: underline;">See current articles</a>';
        header.prepend(notice);
    }
})();

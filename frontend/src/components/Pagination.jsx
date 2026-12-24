export default function Pagination({ total, limit, offset, onChange }) {
    if (total === 0) return null;
    const from = offset + 1;
    const to = Math.min(offset + limit, total);
    return (
        <div className="pager">
            <span>
                {from}–{to} of {total}
            </span>
            <button disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}>
                Previous
            </button>
            <button disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>
                Next
            </button>
        </div>
    );
}
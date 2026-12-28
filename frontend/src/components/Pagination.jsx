import { ChevronLeft, ChevronRight } from "lucide-react";

export default function Pagination({ total, limit, offset, onChange }) {
    if (total === 0) return null;
    const from = offset + 1;
    const to = Math.min(offset + limit, total);
    return (
        <div className="pager">
            <span>
                {from}–{to} of {total}
            </span>
            <button
                type="button"
                className="btn-secondary btn-sm"
                disabled={offset === 0}
                onClick={() => onChange(Math.max(0, offset - limit))}
            >
                <ChevronLeft size={14} aria-hidden="true" />
                Previous
            </button>
            <button
                type="button"
                className="btn-secondary btn-sm"
                disabled={offset + limit >= total}
                onClick={() => onChange(offset + limit)}
            >
                Next
                <ChevronRight size={14} aria-hidden="true" />
            </button>
        </div>
    );
}

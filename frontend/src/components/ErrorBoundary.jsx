import { Component } from "react";
import { AlertCircle } from "lucide-react";

export default class ErrorBoundary extends Component {
    state = { error: null };
    static getDerivedStateFromError(error) {
        return { error };
    }
    render() {
        if (this.state.error) {
            return (
                <div className="page">
                    <div className="error" role="alert">
                        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                            <AlertCircle size={18} aria-hidden="true" />
                            <span>Something went wrong on this page: {this.state.error.message}</span>
                        </div>
                        <button type="button" className="btn-secondary btn-sm" onClick={() => this.setState({ error: null })}>
                            Try again
                        </button>
                    </div>
                </div>
            );
        }
        return this.props.children;
    }
}

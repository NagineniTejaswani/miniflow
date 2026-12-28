import { Component } from "react";

export default class ErrorBoundary extends Component {
    state = { error: null };
    static getDerivedStateFromError(error) {
        return { error };
    }
    render() {
        if (this.state.error) {
            return (
                <div className="error" role="alert">
                    Something went wrong on this page: {this.state.error.message}
                </div>
            );
        }
        return this.props.children;
    }
}
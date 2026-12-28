import hello from "./hello.yaml?raw";
import orders from "./orders-pipeline.yaml?raw";
import parallel from "./parallel-pipeline.yaml?raw";
import retry from "./retry-demo.yaml?raw";
import inputsDemo from "./inputs-demo.yaml?raw";

export const TEMPLATES = [
    {
        id: "hello",
        label: "Hello (1 job)",
        description: "Minimal single-container workflow that prints a greeting.",
        yaml: hello,
    },
    {
        id: "parallel",
        label: "Parallel pipeline (diamond)",
        description: "Fan-out / fan-in DAG where test_a and test_b run concurrently.",
        yaml: parallel,
    },
    {
        id: "retry",
        label: "Retry demo",
        description: "Demonstrates automatic retries with exponential backoff on flaky jobs.",
        yaml: retry,
    },
    {
        id: "orders",
        label: "Orders data pipeline (needs orders.csv)",
        description: "Multi-stage data pipeline requiring an orders.csv file input.",
        yaml: orders,
    },
    {
        id: "inputs",
        label: "Inputs demo (file, files, text)",
        description: "Shows required file, optional multi-file, and text input declarations.",
        yaml: inputsDemo,
    },
];

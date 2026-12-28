import hello from "./hello.yaml?raw";
import orders from "./orders-pipeline.yaml?raw";
import parallel from "./parallel-pipeline.yaml?raw";
import retry from "./retry-demo.yaml?raw";
import inputsDemo from "./inputs-demo.yaml?raw";

export const TEMPLATES = [
    { id: "hello", label: "Hello (1 job)", yaml: hello },
    { id: "parallel", label: "Parallel pipeline (diamond)", yaml: parallel },
    { id: "retry", label: "Retry demo", yaml: retry },
    { id: "orders", label: "Orders data pipeline (needs orders.csv)", yaml: orders },
    { id: "inputs", label: "Inputs demo (file, files, text)", yaml: inputsDemo },
];
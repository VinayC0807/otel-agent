# Killercoda: Python auto-instrumentation → OpenTelemetry Collector → Grafana Tempo

This lab uses the OpenTelemetry Operator's Python auto-instrumentation injection. The Flask apps contain **no OpenTelemetry SDK or tracing code**. The Operator injects the Python agent into the Pods.

## Architecture

`order-service` --HTTP request--> `payment-service`
`Python auto-instrumentation` → `OTel Collector` → `Tempo` → `Grafana`

Assumptions:
- Kubernetes namespace: `observability`
- An OpenTelemetry Collector Service named `otel-collector` exposes HTTP/OTLP port `4318`
- Tempo accepts OTLP/HTTP on port `4318`, and its query API is available on `3200`
- Grafana is connected to Tempo using its query API on port `3200`

If these resources already exist, inspect them first. Do not reinstall your working Tempo/Collector stack.

## 0. Inspect existing stack

```bash
kubectl get ns
kubectl get pods,svc -n observability
kubectl get svc -n observability otel-collector tempo
```

Expected service ports:
- `otel-collector`: 4318/TCP (HTTP); optionally 4317/TCP (gRPC)
- `tempo`: 4318/TCP (OTLP/HTTP receiver) and 3200/TCP (query API)

If names differ, change the endpoint in `k8s/instrumentation.yaml` and the Collector exporter configuration accordingly.

## 1. Create namespace

```bash
kubectl create namespace observability --dry-run=client -o yaml | kubectl apply -f -
```

## 2. Install cert-manager (required by the Operator webhook)

Check first:
```bash
kubectl get pods -n cert-manager
```

If cert-manager is not installed, install a current supported release using its official installation instructions:
https://cert-manager.io/docs/installation/
Then wait until its controller, webhook and cainjector Pods are Ready:
```bash
kubectl get pods -n cert-manager -w
```

## 3. Install OpenTelemetry Operator

```bash
kubectl apply -f https://github.com/open-telemetry/opentelemetry-operator/releases/latest/download/opentelemetry-operator.yaml
kubectl get pods -n opentelemetry-operator-system
kubectl get crd | grep opentelemetry
```

Wait for the Operator deployment and its webhook to become ready. If the playground blocks admission webhooks or cluster-scoped CRDs, this lab may not work in that playground.

## 4. Create the Python Instrumentation resource

Apply this **before** creating or restarting application Pods:
```bash
kubectl apply -f k8s/instrumentation.yaml
kubectl get instrumentation -n observability
```

The endpoint must be reachable from app Pods. Python auto-instrumentation uses OTLP/HTTP protobuf. The explicit protocol environment setting below avoids depending on Operator-version defaults.

## 5. Build and deploy the two apps

The app source is under `app/`. The Deployments mount source from ConfigMaps and install the small app requirements at container start. This is convenient for a learning playground but not a production image build.

Create ConfigMaps:
```bash
kubectl create configmap order-app \
  --from-file=app.py=app/order-service/app.py \
  --from-file=requirements.txt=app/order-service/requirements.txt \
  -n observability --dry-run=client -o yaml | kubectl apply -f -

kubectl create configmap payment-app \
  --from-file=app.py=app/payment-service/app.py \
  --from-file=requirements.txt=app/payment-service/requirements.txt \
  -n observability --dry-run=client -o yaml | kubectl apply -f -
```

Apply the Deployments and Services:
```bash
kubectl apply -f k8s/order-service.yaml
kubectl apply -f k8s/payment-service.yaml
kubectl rollout status deployment/payment-service -n observability
kubectl rollout status deployment/order-service -n observability
```

Confirm that the init container was injected:
```bash
kubectl get pods -n observability
kubectl describe pod -n observability -l app=order-service
kubectl describe pod -n observability -l app=payment-service
```
Look for an init container named similar to `opentelemetry-auto-instrumentation` and injected environment variables / volume mounts. Exact details can vary by Operator version.

## 6. Generate traffic

```bash
kubectl port-forward -n observability svc/order-service 8080:8080
```
In a second terminal:
```bash
curl http://localhost:8080/
curl http://localhost:8080/order
```
Repeat `/order` several times. The order endpoint calls payment-service, creating a cross-service HTTP request. The injected agent should create Flask server spans and an outbound HTTP client span; the payment Pod's agent should create the corresponding server span.

If port-forward is inconvenient, run an in-cluster request:
```bash
kubectl run traffic-generator -n observability --rm -it --restart=Never \
  --image=curlimages/curl -- \
  sh -c 'for i in 1 2 3 4 5; do curl -s http://order-service:8080/order; echo; done'
```

## 7. View traces in Grafana

1. Open Grafana.
2. Go to Connections → Data sources → Add data source → Tempo.
3. Set the URL to `http://tempo.observability.svc.cluster.local:3200` when Grafana runs inside the same cluster and can resolve that Service.
4. Save & test.
5. Open Explore, select Tempo, and search for traces. Choose `order-service` or inspect recent traces.
6. Open a trace and confirm spans for both `order-service` and `payment-service`.

Port meanings:
- `4318`: OTLP/HTTP ingest (app/Collector traffic)
- `3200`: Tempo query API (Grafana data source)
Do not configure Grafana's Tempo data source to use port 4318.

## 8. Troubleshooting

### No Instrumentation resource / CRD
```bash
kubectl get crd | grep opentelemetry
kubectl get pods -n opentelemetry-operator-system
kubectl logs -n opentelemetry-operator-system deployment/opentelemetry-operator-controller-manager
```

### Agent not injected
- Ensure `Instrumentation` exists in `observability` before app Pods are created.
- Ensure the annotation is under `spec.template.metadata.annotations`.
- Check Pod events and Operator logs:
```bash
kubectl describe pod -n observability <pod-name>
kubectl logs -n opentelemetry-operator-system deployment/opentelemetry-operator-controller-manager
```
- Recreate Pods after correcting the Instrumentation resource:
```bash
kubectl rollout restart deployment/order-service -n observability
kubectl rollout restart deployment/payment-service -n observability
```

### No spans in Tempo
```bash
kubectl get svc otel-collector tempo -n observability
kubectl get pods -n observability
kubectl logs deployment/order-service -n observability
kubectl logs deployment/payment-service -n observability
kubectl logs <collector-pod> -n observability
```
Check that:
- Collector OTLP receiver listens on `0.0.0.0:4318`, not only localhost.
- Collector has a traces pipeline exporting to Tempo.
- Collector Service selects the Collector Pods and exposes targetPort 4318.
- Tempo's OTLP/HTTP receiver is enabled and reachable on 4318.
- The Instrumentation endpoint is `http://otel-collector.observability.svc.cluster.local:4318`.
- The app Pods can pull Python packages from the internet during startup.

### Cleanup
```bash
kubectl delete -f k8s/order-service.yaml --ignore-not-found
kubectl delete -f k8s/payment-service.yaml --ignore-not-found
kubectl delete -f k8s/instrumentation.yaml --ignore-not-found
kubectl delete configmap order-app payment-app -n observability --ignore-not-found
```
Do not delete the Collector, Tempo, Grafana, or namespace if they are shared with other labs.

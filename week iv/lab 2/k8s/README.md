# Lab 2: the todo app on Kubernetes (minikube)

Manifests for Lab 2 of *Containerized Architecture* (Lecture 2, Kubernetes foundations).
They use only what Lecture 2 covers: a Namespace, Deployments, Services, two
ConfigMaps and one Secret.

| File | Objects |
|------|---------|
| `00-namespace.yaml` | Namespace `todo` |
| `01-configmap-nginx.yaml` | ConfigMap `nginx-conf` (frontend nginx config) |
| `02-configmap-db-init.yaml` | ConfigMap `db-init` (seed SQL) |
| `10-db.yaml` | Deployment + Service `db` (PostgreSQL, **no volume on purpose**) |
| `11-redis.yaml` | Deployment + Service `redis` |
| `20-backend.yaml` | Deployment (2 replicas) + Service `backend` |
| `21-frontend.yaml` | Deployment + NodePort Service `frontend` (30080) |

The Secret `db-password` is **not** in this folder. Create it with kubectl
(see below) or from `examples/secret.example.yaml`.

## Run it (from the repository root)

```bash
minikube start --driver=docker

docker build -t todo-backend:1.0 ./backend
docker build -t todo-frontend:1.0 ./frontend
minikube image load todo-backend:1.0
minikube image load todo-frontend:1.0

kubectl apply -f k8s/00-namespace.yaml
kubectl config set-context --current --namespace=todo
kubectl create secret generic db-password --from-literal=password=lab-only-password

kubectl apply -f k8s/
kubectl get pods --watch

kubectl port-forward svc/frontend 8080:80     # http://localhost:8080
```

## Clean up

```bash
kubectl delete namespace todo
minikube stop
```

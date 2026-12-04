# Lab 3: the todo app, production-like (minikube)

Manifests for Lab 3 of *Containerized Architecture* (Lecture 3: configuration,
storage and workloads). Compared with Lab 2 (`week iii/todo-k8s`):

| File | Objects | New in Lab 3 |
|------|---------|--------------|
| `00-namespace.yaml` | Namespace `todo` | |
| `01-configmap-nginx.yaml` | ConfigMap `nginx-conf` | |
| `02-configmap-db-init.yaml` | ConfigMap `db-init` | |
| `03-configmap-backend.yaml` | ConfigMap `backend-config` | settings via `envFrom` |
| `10-db.yaml` | headless Service + **StatefulSet** `db` | claim `data-db-0`, password as a file |
| `11-redis.yaml` | Deployment + Service `redis` | requests and limits |
| `20-backend.yaml` | Deployment + Service `backend` | ConfigMap, Secret file, requests and limits |
| `21-frontend.yaml` | Deployment + Service `frontend` | ClusterIP instead of NodePort |
| `30-ingress.yaml` | **Ingress** `todo` (host `todo.local`) | `/api` to backend, `/` to frontend |
| `40-backup.yaml` | PVC `db-backups` + **CronJob** `db-backup` | nightly `pg_dump` |

`examples/node-agent.yaml` is a small **DaemonSet** used in experiment 4.
The Secret `db-password` is not in Git; create it with kubectl.
Health probes come in Lecture 4.

## Run it (from this folder)

```bash
minikube start --driver=docker
minikube addons enable ingress
minikube addons enable metrics-server

docker build -t todo-backend:1.0 ./backend
docker build -t todo-frontend:1.0 ./frontend
minikube image load todo-backend:1.0
minikube image load todo-frontend:1.0

kubectl delete namespace todo --ignore-not-found      # remove Lab 2
kubectl apply -f k8s/00-namespace.yaml
kubectl config set-context --current --namespace=todo
kubectl create secret generic db-password --from-literal=password=lab-only-password

kubectl apply -f k8s/
kubectl get pods --watch
```

Open the app through the Ingress:

* Linux: add `$(minikube ip) todo.local` to `/etc/hosts`, open http://todo.local
* macOS / Windows: run `minikube tunnel` in its own terminal, add `127.0.0.1 todo.local`
  to the hosts file, open http://todo.local
* Without editing the hosts file: `curl -H "Host: todo.local" http://127.0.0.1/api/health`

## Clean up

```bash
kubectl delete namespace todo      # also deletes the claims and the data
minikube stop
```

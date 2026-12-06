// CD pipeline (Guide §8). Runs in the Jenkins started by scripts/jenkins-up.sh.
//   SCM poll on main -> test -> build images (tag = commit SHA) -> push to the k3d registry
//   -> deploy (scripts/deploy.sh) -> smoke test -> on failure: roll every deployment back.
//   Nightly timer build -> eval Job in the cluster vs the committed baseline (fails on regression).
pipeline {
  agent any
  options {
    timestamps()
    disableConcurrentBuilds()
    buildDiscarder(logRotator(numToKeepStr: '30'))
    timeout(time: 90, unit: 'MINUTES')
  }
  environment {
    NS = 'idea-validator'
    REGISTRY = 'localhost:5005'           // the host's Docker pushes here
    PULL_REGISTRY = 'idea-registry:5005'  // pods pull from here
    BASE_URL = 'http://k3d-idea-serverlb'  // the Ingress, seen from the k3d network
  }
  stages {
    stage('Context') {
      steps {
        script {
          env.TAG = sh(returnStdout: true, script: 'git rev-parse --short HEAD').trim()
          env.NIGHTLY = currentBuild.getBuildCauses('hudson.triggers.TimerTrigger$TimerTriggerCause') ? 'true' : 'false'
          echo "commit ${env.TAG}, nightly=${env.NIGHTLY}"
        }
      }
    }

    stage('Test') {
      when { environment name: 'NIGHTLY', value: 'false' }
      steps {
        // Runs in a throwaway Python container on the host's Docker, sharing this workspace volume.
        sh '''
          docker run --rm --volumes-from "$(hostname)" -w "$WORKSPACE" python:3.12.16-slim bash -c "
            pip install -q -r requirements-dev.txt &&
            ruff check . && ruff format --check . && mypy &&
            python -m contracts.export_schemas --check &&
            pytest -q -p no:cacheprovider libs jobs services"
        '''
      }
    }

    stage('Build images') {
      when { environment name: 'NIGHTLY', value: 'false' }
      steps { sh './scripts/build-images.sh "$TAG"' }
    }

    stage('Push') {
      when { environment name: 'NIGHTLY', value: 'false' }
      steps { sh 'REGISTRY="$REGISTRY" ./scripts/push-images.sh "$TAG"' }
    }

    stage('Deploy') {
      when { environment name: 'NIGHTLY', value: 'false' }
      steps {
        script { env.DEPLOY_STARTED = 'true' }
        withCredentials([file(credentialsId: 'k3d-kubeconfig', variable: 'KUBECONFIG'),
                         file(credentialsId: 'idea-env', variable: 'ENV_FILE')]) {
          sh 'cp "$ENV_FILE" .env.ci && ENV_FILE=.env.ci PULL_REGISTRY="$PULL_REGISTRY" ./scripts/deploy.sh "$TAG"'
        }
      }
      post { always { sh 'rm -f .env.ci' } }
    }

    stage('Smoke test') {
      when { environment name: 'NIGHTLY', value: 'false' }
      steps {
        withCredentials([file(credentialsId: 'k3d-kubeconfig', variable: 'KUBECONFIG')]) {
          sh 'BASE_URL="$BASE_URL" TIMEOUT_S=240 ./scripts/smoke_test.sh'
          sh './scripts/netpol-test.sh'
        }
      }
    }

    stage('Nightly eval') {
      when { environment name: 'NIGHTLY', value: 'true' }
      steps {
        withCredentials([file(credentialsId: 'k3d-kubeconfig', variable: 'KUBECONFIG')]) {
          sh '''
            # run the harness with the image tag that is deployed right now
            DEPLOYED=$(kubectl -n "$NS" get deploy/trace -o jsonpath='{.spec.template.spec.containers[0].image}')
            TAG_NOW="${DEPLOYED##*:}"
            mkdir -p k8s/.generated/eval && cp k8s/jobs/eval.yaml k8s/.generated/eval/
            printf 'namespace: %s\\nresources: [eval.yaml]\\nimages:\\n  - { name: agenticops, newName: %s/agenticops, newTag: "%s" }\\n' \
              "$NS" "$PULL_REGISTRY" "$TAG_NOW" > k8s/.generated/eval/kustomization.yaml
            kubectl -n "$NS" delete job eval --ignore-not-found
            kubectl apply -k k8s/.generated/eval
            kubectl -n "$NS" wait --for=condition=complete --timeout=5400s job/eval &
            ok=$!
            kubectl -n "$NS" wait --for=condition=failed --timeout=5400s job/eval &
            bad=$!
            wait -n $ok $bad || true
            kubectl -n "$NS" logs job/eval > eval-report.txt || true
            cat eval-report.txt
            kubectl -n "$NS" get job eval -o jsonpath='{.status.succeeded}' | grep -q 1
          '''
        }
      }
      post { always { archiveArtifacts artifacts: 'eval-report.txt', allowEmptyArchive: true } }
    }
  }
  post {
    failure {
      script {
        if (env.DEPLOY_STARTED == 'true') {   // a failed test or build never touches the cluster
          echo 'Deploy or smoke test failed: rolling every deployment back to its previous revision'
          withCredentials([file(credentialsId: 'k3d-kubeconfig', variable: 'KUBECONFIG')]) {
            sh '''
              for d in $(kubectl -n "$NS" get deploy -o name); do
                kubectl -n "$NS" rollout undo "$d" || true
              done
              kubectl -n "$NS" get pods
            '''
          }
        }
      }
    }
  }
}

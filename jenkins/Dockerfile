# Jenkins controller for the CD pipeline (Guide §8): Jenkins + docker CLI + kubectl + python3.
# Built and started by scripts/jenkins-up.sh, which joins it to the k3d network and mounts the Docker
# socket, so the pipeline builds images on the host daemon and deploys with kubectl.
FROM jenkins/jenkins:2.528.2-lts-jdk21
USER root
ARG KUBECTL_VERSION=v1.34.2
RUN apt-get update && apt-get install -y --no-install-recommends docker.io python3 curl ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSLo /usr/local/bin/kubectl "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/amd64/kubectl" \
    && chmod +x /usr/local/bin/kubectl
USER jenkins
COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
COPY casc.yaml /var/jenkins_home/casc.yaml
ENV CASC_JENKINS_CONFIG=/var/jenkins_home/casc.yaml JAVA_OPTS=-Djenkins.install.runSetupWizard=false

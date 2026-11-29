FROM ubuntu:22.04

# Public key that is allowed to log in as root via SSH. Passwords are disabled.
# Build with:
#   docker build --build-arg SSH_PUBLIC_KEY="$(cat ~/.ssh/id_ed25519.pub)" -t <your-image> .
ARG SSH_PUBLIC_KEY
RUN test -n "$SSH_PUBLIC_KEY" || (echo "Build argument SSH_PUBLIC_KEY is required" >&2 && exit 1)

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends openssh-server \
 && rm -rf /var/lib/apt/lists/*

RUN mkdir -p /var/run/sshd /root/.ssh \
 && echo "$SSH_PUBLIC_KEY" > /root/.ssh/authorized_keys \
 && chmod 700 /root/.ssh \
 && chmod 600 /root/.ssh/authorized_keys

# Key-based root login only, no password authentication
RUN sed -i -e 's/^#\?PermitRootLogin.*/PermitRootLogin prohibit-password/' \
           -e 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config

# SSH login fix. Otherwise user is kicked off after login
RUN sed 's@session\s*required\s*pam_loginuid.so@session optional pam_loginuid.so@g' -i /etc/pam.d/sshd

RUN echo "export VISIBLE=now" >> /etc/profile

EXPOSE 22
CMD ["/usr/sbin/sshd", "-D"]

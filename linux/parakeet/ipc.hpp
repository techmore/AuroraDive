// Shared by the client and the daemon. Both always come from the same build.
//
// The daemon sends one READY byte once the model is loaded and the connection is
// being served. The client sends an op byte, a u32 byte count and that many bytes
// of 16 kHz mono s16 PCM. The daemon replies with a status byte, a u32 byte count
// and UTF-8 text. All integers use host order because the socket is local.
#pragma once
#include <cerrno>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <string>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <sys/un.h>
#include <unistd.h>

namespace ipc {
constexpr char READY = 'R', TRANSCRIBE = 'T', PING = 'P', QUIT = 'Q', OK = 'K', FAILED = 'F';
constexpr uint32_t RATE = 16000;
constexpr uint32_t MAX_PCM = 120 * RATE * 2;  // Two minutes, twice mic.py's limit.

[[noreturn]] inline void fail(const std::string& what) {
  throw std::runtime_error(what + ": " + std::strerror(errno));
}

struct Fd {
  int n;
  explicit Fd(int value = -1) : n(value) {}
  Fd(Fd&& other) noexcept : n(other.n) { other.n = -1; }
  Fd& operator=(Fd&& other) noexcept {
    std::swap(n, other.n);
    return *this;
  }
  ~Fd() {
    if (n >= 0) close(n);
  }
};

// $XDG_RUNTIME_DIR/auroradive-parakeet, refused unless it is ours and mode 0700.
inline std::string directory() {
  const char* base = std::getenv("XDG_RUNTIME_DIR");
  if (!base || *base != '/') throw std::runtime_error("XDG_RUNTIME_DIR is not set");
  std::string path = std::string(base) + "/auroradive-parakeet";
  if (mkdir(path.c_str(), 0700) && errno != EEXIST) fail(path);
  struct stat info;
  if (lstat(path.c_str(), &info)) fail(path);
  if (!S_ISDIR(info.st_mode) || info.st_uid != geteuid() || (info.st_mode & 077))
    throw std::runtime_error(path + " is not a private directory");
  return path;
}

inline sockaddr_un address(const std::string& dir) {
  sockaddr_un addr{};
  addr.sun_family = AF_UNIX;
  std::string path = dir + "/socket";
  if (path.size() >= sizeof addr.sun_path) throw std::runtime_error("socket path is too long");
  std::memcpy(addr.sun_path, path.c_str(), path.size() + 1);
  return addr;
}

inline bool same_user(int fd) {
  ucred peer{};
  socklen_t size = sizeof peer;
  return !getsockopt(fd, SOL_SOCKET, SO_PEERCRED, &peer, &size) && peer.uid == geteuid();
}

inline void timeout(int fd, int seconds) {
  timeval value{seconds, 0};
  setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &value, sizeof value);
  setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &value, sizeof value);
}

inline bool receive(int fd, void* data, size_t size) {
  for (auto* p = static_cast<char*>(data); size;) {
    ssize_t n = recv(fd, p, size, 0);
    if (n < 0 && errno == EINTR) continue;
    if (n <= 0) return false;
    p += n;
    size -= n;
  }
  return true;
}

inline bool transmit(int fd, const void* data, size_t size) {
  for (auto* p = static_cast<const char*>(data); size;) {
    ssize_t n = send(fd, p, size, MSG_NOSIGNAL);
    if (n < 0 && errno == EINTR) continue;
    if (n <= 0) return false;
    p += n;
    size -= n;
  }
  return true;
}

inline bool message(int fd, char kind, const void* data, uint32_t size) {
  return transmit(fd, &kind, 1) && transmit(fd, &size, sizeof size) && transmit(fd, data, size);
}
}  // namespace ipc

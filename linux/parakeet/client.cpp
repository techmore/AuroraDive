// Prints the transcript of one WAV file, starting the daemon when needed.
// Does not link sherpa-onnx, so each call starts in a few milliseconds.
#include "ipc.hpp"

#include <algorithm>
#include <chrono>
#include <fcntl.h>
#include <fstream>
#include <iostream>
#include <iterator>
#include <sys/wait.h>
#include <vector>

using Clock = std::chrono::steady_clock;

static std::vector<char> read_wav(const char* path) {
  std::ifstream file(path, std::ios::binary);
  if (!file) ipc::fail(path);
  auto need = [&](void* data, size_t size) {
    if (!file.read(static_cast<char*>(data), size)) throw std::runtime_error("truncated WAV");
  };
  char riff[12];
  need(riff, sizeof riff);
  if (std::memcmp(riff, "RIFF", 4) || std::memcmp(riff + 8, "WAVE", 4))
    throw std::runtime_error("not a WAV file");
  for (bool valid = false;;) {
    struct { char id[4]; uint32_t size; } chunk;
    need(&chunk, sizeof chunk);
    if (!std::memcmp(chunk.id, "data", 4)) {
      if (!valid) throw std::runtime_error("expected 16 kHz mono 16-bit PCM");
      // Streaming writers leave a placeholder size, so read at most what exists.
      size_t limit = std::min<size_t>(chunk.size, ipc::MAX_PCM + 1);
      std::vector<char> pcm(limit);
      file.read(pcm.data(), limit);
      pcm.resize(file.gcount());
      if (pcm.size() > ipc::MAX_PCM) throw std::runtime_error("recording is longer than 120 seconds");
      pcm.resize(pcm.size() & ~size_t{1});
      return pcm;
    }
    uint32_t skip = chunk.size;
    if (!std::memcmp(chunk.id, "fmt ", 4)) {
      struct { uint16_t tag, channels; uint32_t rate, bytes; uint16_t align, bits; } format;
      if (chunk.size < sizeof format) throw std::runtime_error("malformed WAV");
      need(&format, sizeof format);
      skip -= sizeof format;
      valid = format.tag == 1 && format.channels == 1 && format.rate == ipc::RATE && format.bits == 16;
    }
    file.seekg(static_cast<std::streamoff>(skip) + (chunk.size & 1), std::ios::cur);
  }
}

static ipc::Fd dial(const std::string& dir) {
  auto addr = ipc::address(dir);
  ipc::Fd fd(socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0));
  if (fd.n < 0) ipc::fail("socket");
  if (connect(fd.n, reinterpret_cast<sockaddr*>(&addr), sizeof addr)) return ipc::Fd();
  if (!ipc::same_user(fd.n)) throw std::runtime_error("socket belongs to another user");
  return fd;
}

// Detach fully. An inherited stdout would keep the caller's pipe open.
static void spawn(const std::string& dir) {
  char self[4096];
  ssize_t length = readlink("/proc/self/exe", self, sizeof self - 1);
  if (length < 0) ipc::fail("/proc/self/exe");
  std::string path(self, length);
  path = path.substr(0, path.rfind('/')) + "/parakeetd";
  std::string log = dir + "/log";
  pid_t child = fork();
  if (child < 0) ipc::fail("fork");
  if (child == 0) {
    setsid();
    if (fork()) _exit(0);
    int in = open("/dev/null", O_RDWR);
    int out = open(log.c_str(), O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW, 0600);
    if (in < 0 || out < 0 || chdir("/")) _exit(1);
    dup2(in, 0);
    dup2(in, 1);
    dup2(out, 2);
    close_range(3, ~0U, 0);
    execl(path.c_str(), path.c_str(), nullptr);
    _exit(1);
  }
  while (waitpid(child, nullptr, 0) < 0 && errno == EINTR) {}
}

// Returns a connection that the daemon has started to serve.
static ipc::Fd session(const std::string& dir) {
  // The second attempt covers a daemon that reached its idle limit as we connected.
  for (int attempt = 0; attempt < 2; ++attempt) {
    auto fd = dial(dir);
    if (fd.n < 0) {
      spawn(dir);
      auto end = Clock::now() + std::chrono::seconds(5);
      while (fd.n < 0 && Clock::now() < end) {
        usleep(10000);
        fd = dial(dir);
      }
    }
    if (fd.n < 0) continue;
    ipc::timeout(fd.n, 30);
    char ready;
    if (ipc::receive(fd.n, &ready, 1) && ready == ipc::READY) return fd;
  }
  throw std::runtime_error("daemon did not start, see " + dir + "/log");
}

static std::string request(const ipc::Fd& fd, char op, const std::vector<char>& pcm = {}) {
  char status;
  uint32_t size;
  if (!ipc::message(fd.n, op, pcm.data(), static_cast<uint32_t>(pcm.size())) ||
      !ipc::receive(fd.n, &status, 1) || !ipc::receive(fd.n, &size, sizeof size) || size > 1 << 20)
    throw std::runtime_error("daemon stopped responding");
  std::string reply(size, '\0');
  if (!ipc::receive(fd.n, reply.data(), size)) throw std::runtime_error("daemon stopped responding");
  if (status != ipc::OK) throw std::runtime_error(reply);
  return reply;
}

int main(int argc, char** argv) {
  std::string arg = argc == 2 ? argv[1] : "";
  if (arg.empty() || (arg[0] == '-' && arg != "--warm" && arg != "--stop")) {
    std::cerr << "usage: parakeet-transcribe FILE.wav | --warm | --stop\n";
    return 2;
  }
  try {
    umask(077);
    if (arg == "--stop") {
      auto fd = dial(ipc::directory());
      char byte;
      if (fd.n < 0) return 0;
      ipc::timeout(fd.n, 30);
      if (ipc::receive(fd.n, &byte, 1)) request(fd, ipc::QUIT);
      return 0;
    }
    if (arg == "--warm") {
      request(session(ipc::directory()), ipc::PING);
      return 0;
    }
    auto pcm = read_wav(argv[1]);
    auto text = request(session(ipc::directory()), ipc::TRANSCRIBE, pcm);
    auto begin = text.find_first_not_of(" \t\r\n");
    if (begin != std::string::npos)
      std::cout << text.substr(begin, text.find_last_not_of(" \t\r\n") - begin + 1) << std::endl;
    return std::cout ? 0 : 1;
  } catch (const std::exception& error) {
    std::cerr << "parakeet-transcribe: " << error.what() << std::endl;
    return 1;
  }
}

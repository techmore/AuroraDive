// Keeps one Parakeet recognizer in memory and serves one request at a time.
#include "ipc.hpp"

#include <fcntl.h>
#include <iostream>
#include <poll.h>
#include <sherpa-onnx/c-api/cxx-api.h>
#include <sys/file.h>
#include <sys/resource.h>
#include <vector>

using namespace sherpa_onnx::cxx;

static int setting(const char* name, int fallback, int low, int high) {
  const char* raw = std::getenv(name);
  if (!raw || !*raw) return fallback;
  char* end;
  errno = 0;
  long value = std::strtol(raw, &end, 10);
  if (errno || *end || value < low || value > high)
    throw std::runtime_error(std::string(name) + " is out of range");
  return static_cast<int>(value);
}

static std::string model_directory() {
  if (const char* path = std::getenv("AURORADIVE_PARAKEET_MODEL")) return path;
  const char* data = std::getenv("XDG_DATA_HOME");
  const char* home = std::getenv("HOME");
  if (data && *data) return std::string(data) + "/auroradive/parakeet/model";
  if (!home) throw std::runtime_error("HOME is not set");
  return std::string(home) + "/.local/share/auroradive/parakeet/model";
}

static OfflineRecognizer load(int threads) {
  std::string dir = model_directory() + "/";
  OfflineRecognizerConfig config;
  auto& model = config.model_config;
  model.transducer.encoder = dir + "encoder.int8.onnx";
  model.transducer.decoder = dir + "decoder.int8.onnx";
  model.transducer.joiner = dir + "joiner.int8.onnx";
  model.tokens = dir + "tokens.txt";
  model.num_threads = threads;
  for (auto& file : {model.transducer.encoder, model.transducer.decoder,
                     model.transducer.joiner, model.tokens})
    if (access(file.c_str(), R_OK)) ipc::fail(file);
  auto recognizer = OfflineRecognizer::Create(config);
  if (!recognizer.Get()) throw std::runtime_error("could not load the model");
  return recognizer;
}

static std::string transcribe(const OfflineRecognizer& recognizer, const std::vector<int16_t>& pcm) {
  // Less than 100 ms holds no word, and feature extraction needs several frames.
  if (pcm.size() < ipc::RATE / 10) return "";
  std::vector<float> samples(pcm.size());
  for (size_t i = 0; i < pcm.size(); ++i) samples[i] = pcm[i] / 32768.f;
  auto stream = recognizer.CreateStream();
  stream.AcceptWaveform(ipc::RATE, samples.data(), static_cast<int32_t>(samples.size()));
  recognizer.Decode(&stream);
  return recognizer.GetResult(&stream).text;
}

// Returns false when asked to quit.
static bool serve(int peer, const OfflineRecognizer& recognizer) {
  ipc::timeout(peer, 5);
  char op;
  uint32_t size;
  if (!ipc::same_user(peer) || !ipc::transmit(peer, &ipc::READY, 1) ||
      !ipc::receive(peer, &op, 1) || !ipc::receive(peer, &size, sizeof size) ||
      size > ipc::MAX_PCM || size % 2)
    return true;
  std::vector<int16_t> pcm(size / 2);
  if (!ipc::receive(peer, pcm.data(), size)) return true;
  // mic.py kills draft clients when recording stops. Do not decode for them.
  char extra;
  if (recv(peer, &extra, 1, MSG_PEEK | MSG_DONTWAIT) == 0) return true;
  char status = ipc::OK;
  std::string reply;
  if (op == ipc::TRANSCRIBE) {
    try {
      reply = transcribe(recognizer, pcm);
    } catch (const std::exception& error) {
      std::cerr << "recognition: " << error.what() << std::endl;
      status = ipc::FAILED;
      reply = "recognition failed";
    }
  }
  ipc::message(peer, status, reply.data(), static_cast<uint32_t>(reply.size()));
  return op != ipc::QUIT;
}

static int run() {
  umask(077);
  rlimit none{0, 0};
  setrlimit(RLIMIT_CORE, &none);  // Audio must not reach a core dump.
  int idle = setting("AURORADIVE_PARAKEET_IDLE", 900, 0, 86400);
  int threads = setting("AURORADIVE_PARAKEET_THREADS", 4, 1, 64);
  std::string dir = ipc::directory();
  ipc::Fd lock(open((dir + "/lock").c_str(), O_RDWR | O_CREAT | O_CLOEXEC, 0600));
  if (lock.n < 0) ipc::fail("lock");
  // Wait briefly in case the previous daemon is exiting, then yield to a live one.
  for (int tries = 0; flock(lock.n, LOCK_EX | LOCK_NB); ++tries) {
    if (errno != EWOULDBLOCK && errno != EINTR) ipc::fail("lock");
    if (tries == 100) return 0;
    usleep(20000);
  }
  struct stat log;
  if (!fstat(2, &log) && S_ISREG(log.st_mode) && ftruncate(2, 0)) ipc::fail("log");

  auto addr = ipc::address(dir);
  ipc::Fd server(socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0));
  if (server.n < 0) ipc::fail("socket");
  unlink(addr.sun_path);  // Stale, since this process holds the lock.
  if (bind(server.n, reinterpret_cast<sockaddr*>(&addr), sizeof addr)) ipc::fail("bind");
  // Listen before loading so concurrent clients queue instead of spawning again.
  if (listen(server.n, 16)) ipc::fail("listen");
  struct Unlink {
    const char* path;
    ~Unlink() { unlink(path); }
  } cleanup{addr.sun_path};

  auto recognizer = load(threads);
  for (;;) {
    pollfd ready{server.n, POLLIN, 0};
    int n = poll(&ready, 1, idle ? idle * 1000 : -1);
    if (n == 0) return 0;
    if (n < 0) {
      if (errno == EINTR) continue;
      ipc::fail("poll");
    }
    ipc::Fd peer(accept4(server.n, nullptr, nullptr, SOCK_CLOEXEC));
    if (peer.n >= 0 && !serve(peer.n, recognizer)) return 0;
  }
}

int main() {
  try {
    return run();
  } catch (const std::exception& error) {
    std::cerr << "parakeetd: " << error.what() << std::endl;
    return 1;
  }
}

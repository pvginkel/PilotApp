// Command pilot-codeproxy is the editors' proxy: it publishes the VS Code of
// each environment of its stage's fleet under /code/<environment id> of
// Pilot's origin (design 8). Its configuration is its environment's;
// internal/config names the variables.
package main

import (
	"context"
	"fmt"
	"log/slog"
	"net"
	"os"
	"os/signal"
	"syscall"

	"github.com/pvginkel/PilotApp/codeproxy/internal/config"
	"github.com/pvginkel/PilotApp/codeproxy/internal/proxy"
)

func main() {
	logger := slog.New(slog.NewTextHandler(os.Stderr, nil))
	if err := run(logger); err != nil {
		logger.Error("pilot-codeproxy ended", "error", err)
		os.Exit(1)
	}
}

func run(logger *slog.Logger) error {
	cfg, err := config.FromEnv(os.LookupEnv)
	if err != nil {
		return err
	}
	editors, err := proxy.New(cfg, logger)
	if err != nil {
		return err
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	listener, err := (&net.ListenConfig{}).Listen(ctx, "tcp", fmt.Sprintf(":%d", cfg.Port))
	if err != nil {
		return err
	}
	if cfg.SignInOff {
		logger.Warn("the editors are open to anyone: " + config.SignInVar + " is off")
	}
	logger.Info("pilot-codeproxy is publishing the editors", "controller", cfg.ControllerURL, "port", cfg.Port)
	return editors.Serve(ctx, listener)
}

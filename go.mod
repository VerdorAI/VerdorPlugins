module github.com/VerdorAI/VerdorPlugins

go 1.26.0

require (
	github.com/VerdorAI/VerdorDaemon v0.0.0
	google.golang.org/grpc v1.84.0
)

require (
	golang.org/x/net v0.63.0 // indirect
	golang.org/x/sys v0.50.0 // indirect
	golang.org/x/text v0.44.0 // indirect
	google.golang.org/genproto/googleapis/rpc v0.0.0-20260715232425-e75dac1f907d // indirect
	google.golang.org/protobuf v1.36.12 // indirect
)

replace github.com/VerdorAI/VerdorDaemon => ../VerdorDaemon

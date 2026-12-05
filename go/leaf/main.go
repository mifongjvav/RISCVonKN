package main

var buf [32]byte

//go:noinline
//go:nosplit
func Fib(n uint64) uint64 {
	var a, b uint64 = 0, 1
	for i := uint64(0); i < n; i++ {
		a, b = b, a+b
	}
	return a
}

//go:noinline
//go:nosplit
func Format(n uint64) int {
	var digits [20]byte
	i := 0
	for {
		digits[i] = byte('0' + n%10)
		n = n / 10
		i++
		if n == 0 {
			break
		}
	}
	for j := 0; j < i; j++ {
		buf[j] = digits[i-1-j]
	}
	buf[i] = '\n'
	return i + 1
}

func write(b *[32]byte, n uint64)

//go:nosplit
func main() {
	write(&buf, uint64(Format(Fib(20))))
}

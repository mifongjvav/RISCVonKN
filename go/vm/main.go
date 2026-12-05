package main

import "fmt"

func main() {
	sum := 0
	xs := make([]int, 10)
	for i := range xs {
		xs[i] = i
		sum += xs[i]
	}
	fmt.Println("hello from Go on Kitten N")
	fmt.Println("sum", sum)
}

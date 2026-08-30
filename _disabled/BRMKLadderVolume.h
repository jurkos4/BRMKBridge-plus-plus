// BRMK Bridge - власна система лазіння.
//
// Чому не bIsClimbable. Прапорець AStaticMeshProp::bIsClimbable дає механіку
// "підтягнутися на предмет": усі шість стокових climbable-пропів це масивні
// обʼєкти (контейнер, барʼєр, вагон), на які залазять ЗВЕРХУ. Перевірено на
// карті: ані наша драбина, ані сам стоковий контейнер, поставлений поруч,
// персонажа не пускають. Отже це не той механізм.
//
// Чому це працюватиме. ABaseCharacter походить від ACharacter, а
// UBaseCharacterMovementComponent - від UCharacterMovementComponent. Тобто
// персонаж Brick Rigs це звичайний UE-Character, і режим руху йому можна
// перемкнути чистим рушійним API, не торкаючись ігрових класів. Це важливо:
// заголовки гри в нас від модкіта 1.8.4, а сам модкіт 1.10.7, тож лінкуватися
// до ігрового модуля було б ризиковано.
//
// Як воно поводиться. Поки персонаж усередині обʼєму, режим руху -
// MOVE_Flying: рух іде туди, куди дивиться гравець, тому "дивись угору й іди
// вперед" піднімає по драбині. На виході з обʼєму режим повертається, і
// персонаж або стає на дах, або падає - залежно від того, де вийшов.

#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "BRMKLadderVolume.generated.h"

class UBoxComponent;

UCLASS(Blueprintable)
class BRMKBRIDGE_API ABRMKLadderVolume : public AActor
{
	GENERATED_BODY()

public:
	ABRMKLadderVolume();

	/** Обʼєм, усередині якого діє лазіння. */
	UPROPERTY(VisibleAnywhere, BlueprintReadOnly, Category = "BRMK|Ladder")
	UBoxComponent* Trigger;

	/**
	 * Наскільки вище за верх обʼєму персонажа ще вважати "на драбині".
	 * Потрібно, щоб на виході нагорі він не зривався назад.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK|Ladder")
	float TopTolerance;

	/** Розмір обʼєму, щоб ставити драбини скриптом. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Ladder")
	void SetBoxExtent(FVector NewExtent);

	UFUNCTION(BlueprintCallable, Category = "BRMK|Ladder")
	FVector GetBoxExtent() const;

	/** Скільки персонажів зараз усередині - для перевірки, що обʼєм ловить. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Ladder")
	int32 GetOccupantCount() const;

protected:
	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type Reason) override;

	UFUNCTION()
	void HandleBeginOverlap(UPrimitiveComponent* OverlappedComp, AActor* Other,
		UPrimitiveComponent* OtherComp, int32 OtherBodyIndex,
		bool bFromSweep, const FHitResult& Sweep);

	UFUNCTION()
	void HandleEndOverlap(UPrimitiveComponent* OverlappedComp, AActor* Other,
		UPrimitiveComponent* OtherComp, int32 OtherBodyIndex);

private:
	/** Хто зараз лізе. Слабкі вказівники, щоб не тримати персонажів живими. */
	UPROPERTY()
	TArray<TWeakObjectPtr<class ACharacter>> Occupants;

	void EnterClimb(ACharacter* Character);
	void LeaveClimb(ACharacter* Character);
};
